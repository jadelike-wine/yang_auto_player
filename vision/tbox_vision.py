"""
tbox_vision.py — TBox 视觉智能体引擎

截图上传 → TBox 对话型智能体 → 结构化识别结果。
只用于 dry-run 对照，不参与点击。
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from config import (
    LOG_DIR,
    SCREENSHOT_DIR,
    TBOX_ALLOWED_KINDS,
    TBOX_APP_ID_ENV,
    TBOX_AUTHORIZATION_ENV,
    TBOX_CONVERSATION_ID_ENV,
    TBOX_JSON_REPAIR_ATTEMPTS,
    TBOX_MAX_IMAGE_WIDTH,
    TBOX_RAW_RESPONSE_PREFIX,
    TBOX_UPLOAD_IMAGE_PREFIX,
    TBOX_USER_ID_ENV,
)
from logger import setup_logger
from state import TBoxDetectedTile, TBoxVisionResult

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 延迟 import tboxsdk
# ---------------------------------------------------------------------------

def _import_tboxsdk():
    """延迟导入 tboxsdk，失败时给出清晰提示。"""
    try:
        from tboxsdk.tbox import TboxClient
        return TboxClient
    except ImportError as exc:
        raise ImportError(
            f"tboxsdk 未安装: {exc}。请先运行: pip install tboxsdk"
        ) from exc


# ---------------------------------------------------------------------------
# Query 模板
# ---------------------------------------------------------------------------

_TBOX_QUERY = """\
你是一个游戏画面结构化识别器。请分析图片中的"羊了个羊"游戏画面。只输出 JSON，不要输出 Markdown，不要解释。

需要识别：

1. 底部槽位 tray，从左到右输出图案 kind。
2. 当前可点击的上层牌 clickable_tiles，输出 kind、center_x、center_y、confidence。
3. 如果不确定，kind 使用 "unknown"，confidence 降低。
4. 坐标必须是图片内坐标，原点在左上角。
5. 不要猜测完全被遮挡的牌。
6. 图案类别只能从 allowed kinds 中选择：
   ["carrot","grass","bucket","corn","scissors","cabbage","bell","fire","milk","wool","fork","bottle","unknown"]

输出 JSON 格式：
{
  "tray": ["carrot", "bucket"],
  "clickable_tiles": [
    {"kind": "carrot", "center_x": 220, "center_y": 310, "confidence": 0.86, "clickable": true, "note": null}
  ],
  "all_visible_tiles": [],
  "status": "ok"
}

注意：
* 只输出 JSON。
* 不要使用中文图案名。
* 不要输出代码块。
* 不要输出解释。
* 不要猜测被完全遮挡的牌。\
"""


# ---------------------------------------------------------------------------
# TBoxVisionEngine
# ---------------------------------------------------------------------------

class TBoxVisionEngine:
    """TBox 视觉智能体引擎。

    截图上传 → 调用对话型智能体 → 解析结构化 JSON。
    """

    def __init__(
        self,
        authorization_env: str = TBOX_AUTHORIZATION_ENV,
        app_id_env: str = TBOX_APP_ID_ENV,
        user_id_env: str = TBOX_USER_ID_ENV,
        conversation_id_env: str = TBOX_CONVERSATION_ID_ENV,
    ) -> None:
        self.authorization_env = authorization_env
        self.app_id_env = app_id_env
        self.user_id_env = user_id_env
        self.conversation_id_env = conversation_id_env

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def analyze_image(
        self,
        image,
        source_image_path: Path | None = None,
        conversation_id: str | None = None,
    ) -> TBoxVisionResult:
        """分析图片，返回 TBox 识别结果。

        Args:
            image: PIL Image。
            source_image_path: 原始图片路径（可选）。
            conversation_id: 会话 ID（可选，优先于环境变量）。

        Returns:
            TBoxVisionResult
        """
        result = TBoxVisionResult(
            created_at=datetime.now().isoformat(),
        )

        # ---- 1. 检查环境变量 ----
        authorization = os.environ.get(self.authorization_env)
        app_id = os.environ.get(self.app_id_env)
        user_id = os.environ.get(self.user_id_env)

        missing = []
        if not authorization:
            missing.append(self.authorization_env)
        if not app_id:
            missing.append(self.app_id_env)
        if not user_id:
            missing.append(self.user_id_env)

        if missing:
            result.status = "missing_credentials"
            result.error_message = (
                f"Missing environment variables: {', '.join(missing)}. "
                f"Set them before running tbox-check."
            )
            logger.warning(result.error_message)
            return result

        # conversation_id: 参数 > 环境变量 > None
        conv_id = conversation_id or os.environ.get(
            self.conversation_id_env
        )

        # ---- 2. 延迟 import ----
        try:
            TboxClient = _import_tboxsdk()
        except ImportError as exc:
            result.status = "api_error"
            result.error_message = str(exc)
            logger.error(result.error_message)
            return result

        # ---- 3. 准备图片 ----
        from PIL import Image as PILImage

        # 缩放
        upload_path = self._prepare_image(image, source_image_path)

        # ---- 4. 上传文件 ----
        try:
            tbox = TboxClient(authorization=authorization)
            upload_response = tbox.upload_file(file_path=str(upload_path))
        except Exception as exc:
            result.status = "upload_error"
            result.error_message = f"upload_file failed: {exc}"
            logger.error(result.error_message)
            return result

        error_code = str(upload_response.get("errorCode", ""))
        if error_code != "0":
            result.status = "upload_error"
            result.error_message = (
                f"Upload failed: errorCode={error_code}, "
                f"errorMsg={upload_response.get('errorMsg')}, "
                f"solution={upload_response.get('solution')}, "
                f"traceId={upload_response.get('traceId')}"
            )
            logger.error(result.error_message)
            return result

        file_id = str(upload_response.get("data", ""))
        if not file_id:
            result.status = "upload_error"
            result.error_message = "Upload returned empty fileId"
            logger.error(result.error_message)
            return result

        result.uploaded_file_id = file_id
        logger.info("File uploaded: fileId=%s", file_id)

        # ---- 5. 调用对话型智能体 ----
        try:
            from tboxsdk.model.file import File as TBoxFile

            response = tbox.chat(
                app_id=app_id,
                query=_TBOX_QUERY,
                user_id=user_id,
                conversation_id=conv_id,
                files=[TBoxFile(file_id=file_id, type="IMAGE")],
                search_engine=False,
                stream=False,
            )
        except Exception as exc:
            result.status = "api_error"
            result.error_message = f"tbox.chat failed: {exc}"
            logger.error(result.error_message)
            return result

        # ---- 6. 提取文本 ----
        text = self._extract_text_from_tbox_response(response)
        if not text:
            result.status = "api_error"
            result.error_message = "TBox returned empty response"
            logger.error(result.error_message)
            return result

        # ---- 7. 保存原始响应 ----
        result.raw_response_path = self._save_raw_response(text)

        # ---- 8. 解析 JSON ----
        parsed, parse_error = self._parse_json(text)
        if parsed is None:
            result.status = "parse_error"
            result.error_message = f"JSON parse failed: {parse_error}"
            logger.warning(result.error_message)
            return result

        # ---- 9. 构造结果 ----
        result.status = parsed.get("status", "ok")
        result.tray = self._validate_tray(parsed.get("tray", []))

        clickable_raw = parsed.get("clickable_tiles", [])
        result.clickable_tiles = self._validate_tiles(
            clickable_raw, image.width, image.height,
        )

        all_visible_raw = parsed.get("all_visible_tiles")
        if all_visible_raw:
            result.all_visible_tiles = self._validate_tiles(
                all_visible_raw, image.width, image.height,
            )

        if conv_id:
            result.conversation_id = conv_id

        logger.info(
            "TBox result: status=%s, tray=%s, clickable=%d",
            result.status, result.tray, len(result.clickable_tiles),
        )
        return result

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    def _prepare_image(
        self,
        image,
        source_image_path: Path | None = None,
    ) -> Path:
        """准备上传图片：缩放 + 保存到 debug/screenshots/。"""
        from PIL import Image as PILImage

        img = image.copy()
        w, h = img.size

        if w > TBOX_MAX_IMAGE_WIDTH:
            ratio = TBOX_MAX_IMAGE_WIDTH / w
            new_w = TBOX_MAX_IMAGE_WIDTH
            new_h = int(h * ratio)
            img = img.resize((new_w, new_h), PILImage.LANCZOS)
            logger.info("Resized image: %dx%d -> %dx%d", w, h, new_w, new_h)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
        filename = f"{TBOX_UPLOAD_IMAGE_PREFIX}_{ts}.png"
        upload_path = SCREENSHOT_DIR / filename
        img.save(str(upload_path), "PNG")
        logger.info("Upload image saved: %s", upload_path)
        return upload_path

    def _extract_text_from_tbox_response(self, response) -> str:
        """从 TBox 响应中提取文本。

        兼容流式和非流式响应。
        """
        # 如果是字符串，直接返回
        if isinstance(response, str):
            return response

        # 如果是 dict，尝试从常见字段提取
        if isinstance(response, dict):
            # 尝试 data
            data = response.get("data")
            if isinstance(data, str):
                return data
            if isinstance(data, dict):
                text = data.get("text") or data.get("content") or data.get("result")
                if isinstance(text, str):
                    return text
            # 尝试 result/answer
            for key in ("result", "answer", "content", "text"):
                val = response.get(key)
                if isinstance(val, str):
                    return val

        # 如果是可迭代对象（流式），聚合文本
        try:
            chunks = []
            for chunk in response:
                if isinstance(chunk, str):
                    chunks.append(chunk)
                elif isinstance(chunk, dict):
                    text = (
                        chunk.get("text")
                        or chunk.get("content")
                        or chunk.get("data", {}).get("text", "")
                        if isinstance(chunk.get("data"), dict)
                        else ""
                    )
                    if text:
                        chunks.append(text)
                elif hasattr(chunk, "text"):
                    chunks.append(chunk.text)
            if chunks:
                return "".join(chunks)
        except TypeError:
            pass

        # 最后尝试 str()
        text = str(response)
        if text and text != "None":
            return text

        return ""

    def _save_raw_response(self, text: str) -> str:
        """保存原始响应到 debug/logs/。"""
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
        filename = f"{TBOX_RAW_RESPONSE_PREFIX}_{ts}.txt"
        filepath = LOG_DIR / filename
        filepath.write_text(text, encoding="utf-8")
        logger.info("Raw response saved: %s", filepath)
        return str(filepath)

    def _parse_json(self, text: str) -> tuple[dict | None, str | None]:
        """从文本中提取 JSON。

        尝试多种修复策略。
        """
        # 1. 直接解析
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                return data, None
        except json.JSONDecodeError as e:
            last_err = str(e)

        # 2. 提取代码块
        code_block_match = re.search(
            r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL,
        )
        if code_block_match:
            try:
                data = json.loads(code_block_match.group(1))
                if isinstance(data, dict):
                    return data, None
            except json.JSONDecodeError as e:
                last_err = str(e)

        # 3. 提取第一个 {...}
        brace_match = re.search(r"\{.*\}", text, re.DOTALL)
        if brace_match:
            try:
                data = json.loads(brace_match.group(0))
                if isinstance(data, dict):
                    return data, None
            except json.JSONDecodeError as e:
                last_err = str(e)

        # 4. 尝试修复常见错误
        for _ in range(TBOX_JSON_REPAIR_ATTEMPTS):
            # 修复单引号
            fixed = text.replace("'", '"')
            try:
                data = json.loads(fixed)
                if isinstance(data, dict):
                    return data, None
            except json.JSONDecodeError:
                pass

            # 修复末尾多余逗号
            fixed = re.sub(r",\s*([}\]])", r"\1", text)
            try:
                data = json.loads(fixed)
                if isinstance(data, dict):
                    return data, None
            except json.JSONDecodeError:
                pass

        return None, last_err or "Unable to parse JSON"

    def _validate_tray(self, tray: list) -> list[str]:
        """验证 tray 数据。"""
        validated = []
        for kind in tray:
            kind_str = str(kind).strip().lower()
            if kind_str not in TBOX_ALLOWED_KINDS:
                logger.warning("TBox unknown kind in tray: %s -> unknown", kind_str)
                kind_str = "unknown"
            validated.append(kind_str)

        if len(validated) > 7:
            logger.warning(
                "TBox tray too long (%d), truncating to 7", len(validated),
            )
            validated = validated[:7]

        return validated

    def _validate_tiles(
        self,
        tiles: list,
        img_width: int,
        img_height: int,
    ) -> list[TBoxDetectedTile]:
        """验证 tile 数据。"""
        validated = []
        for tile in tiles:
            if not isinstance(tile, dict):
                continue

            kind = str(tile.get("kind", "unknown")).strip().lower()
            if kind not in TBOX_ALLOWED_KINDS:
                note = f"unknown kind '{kind}' replaced"
                kind = "unknown"
            else:
                note = None

            cx = int(tile.get("center_x", 0))
            cy = int(tile.get("center_y", 0))

            # 坐标越界检查
            if cx < 0 or cx >= img_width or cy < 0 or cy >= img_height:
                note = f"coords ({cx},{cy}) out of image ({img_width}x{img_height})"
                logger.warning("TBox tile %s: %s", kind, note)
                # 保留但记录 note

            confidence = tile.get("confidence")
            if confidence is not None:
                try:
                    confidence = float(confidence)
                except (ValueError, TypeError):
                    confidence = None

            clickable = tile.get("clickable")
            if clickable is not None:
                clickable = bool(clickable)

            validated.append(TBoxDetectedTile(
                kind=kind,
                center_x=cx,
                center_y=cy,
                confidence=confidence,
                clickable=clickable,
                note=note or tile.get("note"),
            ))

        return validated

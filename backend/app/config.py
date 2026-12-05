"""Application configuration and default yarn/gauge presets."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[2]
KNOWLEDGE_BASE_DIR = ROOT_DIR / "knowledge_base"
PRIMITIVES_DIR = KNOWLEDGE_BASE_DIR / "primitives"
WORKSPACE_DIR = ROOT_DIR / "workspace"
ORDERS_DIR = WORKSPACE_DIR / "orders"
DEMO_OUTPUT_DIR = WORKSPACE_DIR / "demo_output"
FRONTEND_DIR = ROOT_DIR / "frontend"
DEFAULT_CROCHET_3D_PREVIEW_DIR = ROOT_DIR.parent / "crochet-3d-preview"
DB_PATH = WORKSPACE_DIR / "studio.db"


def ensure_directories() -> None:
    for path in (KNOWLEDGE_BASE_DIR, PRIMITIVES_DIR, WORKSPACE_DIR, ORDERS_DIR, DEMO_OUTPUT_DIR):
        path.mkdir(parents=True, exist_ok=True)


def _load_dotenv() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


class Settings:
    @property
    def llm_mode(self) -> str:
        return os.getenv("LLM_MODE", "mock").strip().lower()

    @property
    def llm_api_key(self) -> str:
        return os.getenv("LLM_API_KEY", "").strip()

    @property
    def llm_base_url(self) -> str:
        return os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")

    @property
    def llm_model(self) -> str:
        return os.getenv("LLM_MODEL", "gpt-4o").strip()

    @property
    def host(self) -> str:
        return os.getenv("HOST", "127.0.0.1")

    @property
    def port(self) -> int:
        return int(os.getenv("PORT", "8765"))

    @property
    def crochet_3d_sdk_dir(self) -> Path:
        """Single source of truth for the standalone Crochet 3D Preview engine (`crochet-3d-preview/src`)."""
        explicit_src = os.getenv("CROCHET_3D_PREVIEW_SRC_DIR", "").strip()
        if explicit_src:
            return Path(explicit_src).expanduser().resolve()
        repo_root = os.getenv("CROCHET_3D_PREVIEW_DIR", "").strip()
        if repo_root:
            p = Path(repo_root).expanduser().resolve()
            return (p / "src") if (p / "src").is_dir() else p
        return (DEFAULT_CROCHET_3D_PREVIEW_DIR / "src").resolve()


settings = Settings()

# 常见玩偶钩织线材密度与真实物理标定预设（含实测塞棉膨胀率与针高宽比，可在 Step 7 试钩后反向校准）
YARN_PRESETS: dict[str, dict[str, Any]] = {
    "4ply_milk_cotton": {
        "yarn_name": "四股牛奶棉",
        "hook_size_mm": 2.0,
        "stitches_per_cm": 2.4,
        "rows_per_cm": 2.6,
        "grams_per_100_stitches": 1.35,
        "stuffing_inflate": 1.06,
        "short_row_lift": 0.88,
    },
    "5ply_milk_cotton": {
        "yarn_name": "五股牛奶棉",
        "hook_size_mm": 2.5,
        "stitches_per_cm": 2.0,
        "rows_per_cm": 2.2,
        "grams_per_100_stitches": 1.85,
        "stuffing_inflate": 1.08,
        "short_row_lift": 0.90,
    },
    "8ply_lace_cotton": {
        "yarn_name": "8号蕾丝棉线",
        "hook_size_mm": 1.25,
        "stitches_per_cm": 3.6,
        "rows_per_cm": 3.9,
        "grams_per_100_stitches": 0.65,
        "stuffing_inflate": 1.04,
        "short_row_lift": 0.85,
    },
    "chenille_thin": {
        "yarn_name": "细雪尼尔线",
        "hook_size_mm": 3.5,
        "stitches_per_cm": 1.5,
        "rows_per_cm": 1.6,
        "grams_per_100_stitches": 2.9,
        "stuffing_inflate": 1.12,
        "short_row_lift": 0.92,
    },
}

CALIBRATION_STORE_PATH = WORKSPACE_DIR / "gauge_calibration.json"


def lookup_yarn_stuffing_inflate(yarn_name: str) -> float:
    """Return physically calibrated stuffing inflation factor for a yarn name (checks user calibration overrides first)."""
    import json

    key = (yarn_name or "").strip()
    if CALIBRATION_STORE_PATH.exists():
        try:
            data = json.loads(CALIBRATION_STORE_PATH.read_text(encoding="utf-8"))
            if key in data and isinstance(data[key], dict) and "stuffing_inflate" in data[key]:
                return float(data[key]["stuffing_inflate"])
        except Exception:
            pass
    for preset in YARN_PRESETS.values():
        if preset["yarn_name"] in key or key in preset["yarn_name"]:
            return float(preset.get("stuffing_inflate", 1.06))
    return 1.06


def record_yarn_calibration_sample(
    yarn_name: str,
    calibration_factor: float,
    stuffing_inflate: float | None = None,
    sample_note: str = "",
) -> dict[str, Any]:
    """Persist real trial-crochet calibration measurements into workspace/gauge_calibration.json (EMA smoothing)."""
    import json
    from datetime import datetime, timezone

    ensure_directories()
    key = (yarn_name or "四股牛奶棉").strip()
    store: dict[str, Any] = {}
    if CALIBRATION_STORE_PATH.exists():
        try:
            store = json.loads(CALIBRATION_STORE_PATH.read_text(encoding="utf-8"))
        except Exception:
            store = {}

    prev = store.get(key, {})
    prev_n = int(prev.get("sample_count", 0))
    prev_cal = float(prev.get("calibration_factor", calibration_factor))
    prev_inf = float(prev.get("stuffing_inflate", lookup_yarn_stuffing_inflate(key)))
    alpha = 1.0 / (prev_n + 1) if prev_n < 4 else 0.25

    new_cal = round(prev_cal * (1.0 - alpha) + float(calibration_factor) * alpha, 4)
    new_inf = (
        round(prev_inf * (1.0 - alpha) + float(stuffing_inflate) * alpha, 4)
        if stuffing_inflate is not None
        else prev_inf
    )
    entry = {
        "yarn_name": key,
        "calibration_factor": max(0.65, min(1.45, new_cal)),
        "stuffing_inflate": max(1.0, min(1.22, new_inf)),
        "sample_count": prev_n + 1,
        "last_note": sample_note,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    store[key] = entry
    CALIBRATION_STORE_PATH.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    return entry

# 10cm / 15cm / 20cm 棉花娃娃与动漫 Q 版人物标准尺码参考（单位: cm）
DOLL_SIZE_PRESETS: dict[str, dict[str, Any]] = {
    "cotton_10cm_normal": {
        "doll_label": "10cm 棉花娃娃（正常体）",
        "height_cm": 10.0,
        "head_circ_cm": 19.5,
        "neck_circ_cm": 7.5,
        "chest_circ_cm": 11.5,
        "waist_circ_cm": 11.5,
        "hip_circ_cm": 12.5,
        "arm_circ_cm": 4.5,
        "foot_length_cm": 2.2,
    },
    "cotton_15cm_normal": {
        "doll_label": "15cm 棉花娃娃（正常体）",
        "height_cm": 15.0,
        "head_circ_cm": 26.5,
        "neck_circ_cm": 10.5,
        "chest_circ_cm": 14.5,
        "waist_circ_cm": 14.5,
        "hip_circ_cm": 16.0,
        "arm_circ_cm": 5.5,
        "foot_length_cm": 3.0,
    },
    "cotton_20cm_normal": {
        "doll_label": "20cm 棉花娃娃（正常体）",
        "height_cm": 20.0,
        "head_circ_cm": 32.0,
        "neck_circ_cm": 12.5,
        "chest_circ_cm": 18.0,
        "waist_circ_cm": 17.5,
        "hip_circ_cm": 20.0,
        "arm_circ_cm": 6.5,
        "foot_length_cm": 3.8,
    },
    "cotton_20cm_chubby": {
        "doll_label": "20cm 棉花娃娃（胖胖体）",
        "height_cm": 20.0,
        "head_circ_cm": 33.0,
        "neck_circ_cm": 13.5,
        "chest_circ_cm": 20.5,
        "waist_circ_cm": 21.0,
        "hip_circ_cm": 23.0,
        "arm_circ_cm": 7.5,
        "foot_length_cm": 4.0,
    },
    "chibi_16cm_anime": {
        "doll_label": "16cm 动漫 Q 版人物（1:1.4 头身比）",
        "height_cm": 16.0,
        "head_circ_cm": 24.0,
        "neck_circ_cm": 7.0,
        "chest_circ_cm": 11.0,
        "waist_circ_cm": 10.0,
        "hip_circ_cm": 12.0,
        "arm_circ_cm": 3.8,
        "foot_length_cm": 2.6,
    },
}

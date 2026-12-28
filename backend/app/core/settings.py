from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import psutil
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# The crawler would otherwise copy the key file into the environment, where every child process sees it.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DUMMY = "dummy_replace_me"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def home() -> Path | None:
    """Folder of an installed copy; a development copy has none and keeps its data in the backend folder."""
    name = os.environ.get("FOREMANFLOW_DATA_DIR", "").strip()
    return Path(name) if name else None


def place(development: str, installed: str) -> Path:
    root = home()
    return root / installed if root else Path(development)


def workers_for(memory_gb: float, cores: int) -> int:
    """One core stays free for the computer, and 4 GB of memory for everything else."""
    return max(1, min(4, cores - 1, int(memory_gb - 4)))


def workers_here() -> int:
    # Windows reports a little less than the memory that is built in.
    memory = round(psutil.virtual_memory().total / 2**30)
    return workers_for(memory, psutil.cpu_count(logical=False) or 2)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_token: SecretStr = SecretStr(DUMMY)
    allowed_origins: str = "http://localhost:3000"
    allowed_hosts: str = ""

    data_dir: Path = Field(default_factory=lambda: place("./data", "user"))
    database_url: str = Field(default_factory=lambda: f"sqlite:///{place('./data', 'user').as_posix()}/store.db")
    checkpoint_db: Path = Field(default_factory=lambda: place("./data", "user") / "checkpoints.db")
    vector_dir: Path = Field(default_factory=lambda: place("./data", "user") / "index")
    # The file in which keys are saved from the settings page.
    key_file: Path = Field(default_factory=lambda: place(".env", "user/.env"))

    ollama_enabled: bool = True
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = 8192
    ollama_seed: int = 7
    ollama_timeout_s: int = 240

    small_model_device: str = "cpu"
    hf_home: Path = Field(default_factory=lambda: place("./data/models", "models"))

    sec_contact_name: SecretStr = SecretStr(DUMMY)
    sec_contact_email: SecretStr = SecretStr(DUMMY)
    epo_ops_key: SecretStr = SecretStr(DUMMY)
    epo_ops_secret: SecretStr = SecretStr(DUMMY)
    openalex_api_key: SecretStr = SecretStr(DUMMY)
    comtrade_api_key: SecretStr = SecretStr(DUMMY)
    # Limits that the user raised for a paid plan; empty means the limit in sources.yaml.
    openalex_daily_usd: float | None = None
    epo_weekly_gb: float | None = None
    sources_waiting: str = ""

    config_dir: Path = BACKEND_ROOT / "config"
    prompt_dir: Path = BACKEND_ROOT / "prompts"
    architecture_file: Path = BACKEND_ROOT / "config" / "architecture.yaml"
    engine_workers: int = Field(default_factory=workers_here)
    engine_stall_seconds: float = 45
    small_models_enabled: bool = True

    def resolve(self, path: Path) -> Path:
        """Anchor a relative path at the backend folder."""
        return path if path.is_absolute() else (BACKEND_ROOT / path).resolve()

    @property
    def data_path(self) -> Path:
        return self.resolve(self.data_dir)

    @property
    def store_url(self) -> str:
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            return prefix + self.resolve(Path(self.database_url.removeprefix(prefix))).as_posix()
        return self.database_url

    @property
    def store_file(self) -> Path:
        return Path(self.store_url.removeprefix("sqlite:///"))

    @property
    def databases(self) -> list[Path]:
        """The record store first, then the saved states of the runs."""
        return [self.store_file, self.resolve(self.checkpoint_db)]

    @property
    def backup_dir(self) -> Path:
        return self.data_path / "backups"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def hosts(self) -> set[str]:
        """Host names this service answers to; loopback names always count."""
        extra = {h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()}
        return LOOPBACK | extra | ({self.api_host.lower()} - {"0.0.0.0", "::"})

    def configured(self, *names: str) -> bool:
        """True when every named key holds a real value."""
        return all(is_real(getattr(self, name)) for name in names)

    def dummy_keys(self) -> list[str]:
        return [n for n, v in self if isinstance(v, SecretStr) and not is_real(v)]

    @property
    def installed(self) -> bool:
        """True in a released copy that the app shell started."""
        return self.app_env == "installed"

    def check_exposure(self) -> None:
        if self.installed and not self.configured("api_token"):
            raise RuntimeError("An installed copy needs a new API_TOKEN at each start")
        if self.api_host not in LOOPBACK and not self.configured("api_token"):
            raise RuntimeError("API_HOST is not loopback: set a real API_TOKEN before starting")


def is_real(secret: SecretStr) -> bool:
    value = secret.get_secret_value()
    return bool(value) and DUMMY not in value


@lru_cache
def get_settings() -> Settings:
    root = home()
    settings = Settings(_env_file=root / "user" / ".env") if root else Settings()
    export_model_home(settings)
    return settings


def export_model_home(settings: Settings) -> None:
    """Set HF_HOME before any model library is imported."""
    os.environ["HF_HOME"] = str(settings.resolve(settings.hf_home))
    # Models are downloaded only by scripts/fetch_models.py.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    # The crawler would otherwise make its own folder in the user's home.
    os.environ.setdefault("CRAWL4_AI_BASE_DIRECTORY", str(settings.data_path / "cache"))

import os
from pathlib import Path

from dotenv import load_dotenv

APP_TITLE = "NBIS Intelligence Terminal"
TICKER = "NBIS"
COMPANY = "Nebius Group"
GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/nebius/jobs?content=true"
WAYBACK_CDX_URL = "https://web.archive.org/cdx/search/cdx"
WAYBACK_REPLAY_PREFIX = "https://web.archive.org/web"

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "nbis_terminal.db"

REQUEST_TIMEOUT = 45
USER_AGENT = "NBIS-Intelligence-Terminal/1.0 personal investment research"

FORWARD_WINDOWS = [5, 20, 60]
MIN_CORRELATION_OBSERVATIONS = 10
MIN_RESEARCH_READY_OBSERVATIONS = 30

CATEGORY_RULES = {
    "Data Center & Hardware": [
        "data center", "datacenter", "hardware", "server", "rack",
        "facilities", "electrical", "mechanical", "critical environment",
        "technician", "capacity", "procurement", "supply chain", "construction"
    ],
    "Cloud Infrastructure & SRE": [
        "site reliability", "sre", "infrastructure", "platform engineer",
        "cloud engineer", "kubernetes", "network", "storage",
        "systems engineer", "devops", "observability", "linux", "database"
    ],
    "AI & Machine Learning": [
        "machine learning", "ml engineer", "ai engineer", "research scientist",
        "research engineer", "applied scientist", "llm", "inference",
        "training", "compiler", "cuda", "gpu", "pytorch", "deep learning"
    ],
    "Sales & Business Development": [
        "account executive", "sales", "business development", "partnership",
        "partner manager", "commercial", "revenue", "go-to-market", "gtm"
    ],
    "Customer Success & Solutions": [
        "customer success", "customer experience", "solutions architect",
        "solution architect", "professional services", "support engineer",
        "implementation", "technical account manag", "field engineer"
    ],
    "Product & Design": [
        "product manager", "product designer", "ux", "ui", "design",
        "product marketing"
    ],
    "Corporate": [
        "finance", "accounting", "legal", "counsel", "people", "recruit",
        "human resources", "compliance", "communications", "marketing",
        "operations", "strategy", "analyst", "security", "office manager"
    ],
}

KEYWORDS = [
    "GPU", "CUDA", "inference", "training", "Kubernetes", "network",
    "storage", "data center", "SRE", "solutions architect",
    "customer success", "sales", "research", "compiler", "PyTorch"
]


# Initiative inference rules. A job may map to multiple initiatives.
INITIATIVE_RULES = {
    "Inference Platform": {
        "terms": [
            "inference", "vllm", "tensorrt", "triton", "serving",
            "model serving", "latency", "throughput", "kv cache"
        ],
        "weight": 1.25,
    },
    "GPU Compute Platform": {
        "terms": [
            "gpu", "cuda", "pytorch", "accelerator", "nvidia",
            "blackwell", "hopper", "grace"
        ],
        "weight": 1.20,
    },
    "High-Performance Networking": {
        "terms": [
            "rdma", "infiniband", "nvlink", "spectrum-x", "ethernet",
            "network fabric", "roce", "networking"
        ],
        "weight": 1.20,
    },
    "Data Center Buildout": {
        "terms": [
            "data center", "datacenter", "rack", "power", "cooling",
            "liquid cooling", "facilities", "critical environment",
            "electrical", "mechanical", "construction"
        ],
        "weight": 1.15,
    },
    "Storage & Data Platform": {
        "terms": [
            "storage", "object storage", "distributed storage", "filesystem",
            "database", "data platform", "ceph", "nvme"
        ],
        "weight": 1.05,
    },
    "Training Platform": {
        "terms": [
            "training", "distributed training", "deep learning", "mlops",
            "ray", "slurm", "scheduler", "checkpoint"
        ],
        "weight": 1.10,
    },
    "Cloud Control Plane": {
        "terms": [
            "kubernetes", "control plane", "cloud platform", "orchestration",
            "container", "api platform", "identity", "billing platform"
        ],
        "weight": 1.00,
    },
    "Enterprise Commercialization": {
        "terms": [
            "account executive", "sales", "business development",
            "solutions architect", "customer success", "partner manager",
            "professional services", "technical account manag"
        ],
        "weight": 0.90,
    },
    "Security & Reliability": {
        "terms": [
            "security", "site reliability", "sre", "observability",
            "incident response", "reliability", "compliance"
        ],
        "weight": 1.00,
    },
}

SIGNAL_COMPONENT_WEIGHTS = {
    "Hiring acceleration": 0.20,
    "Infrastructure expansion": 0.20,
    "AI / ML expansion": 0.15,
    "Initiative intensity": 0.20,
    "Geographic expansion": 0.10,
    "Commercial expansion": 0.10,
    "Posting breadth": 0.05,
}

ACCELERATION_WINDOWS_DAYS = [30, 90]


PEER_BOARDS = {
    "Nebius": {"ats": "greenhouse", "token": "nebius", "ticker": "NBIS", "enabled": True},
    "Lambda": {"ats": "ashby", "token": "Lambda", "ticker": None, "enabled": True},
    "Crusoe": {"ats": "ashby", "token": "Crusoe", "ticker": None, "enabled": True},
}

SEC_CIK = "0001513845"
SEC_COMPANYFACTS_URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{SEC_CIK}.json"
# The SEC asks automated clients to identify themselves with a contact.
SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "")

REVENUE_CONCEPTS = [
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
]
CAPEX_CONCEPTS = [
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
]

RULE_HYPOTHESES = {
    "Infra momentum": {
        "signal": "Infrastructure 30d Growth %",
        "threshold_grid": [5, 10, 15, 20, 25],
        "horizon": 60,
        "direction": "above",
    },
    "AI momentum": {
        "signal": "AI 30d Growth %",
        "threshold_grid": [5, 10, 15, 20, 25],
        "horizon": 60,
        "direction": "above",
    },
    "Net posting flow": {
        "signal": "Net Change Per 30 Days",
        "threshold_grid": [5, 10, 20, 30, 40],
        "horizon": 20,
        "direction": "above",
    },
    "Technical mix": {
        "signal": "Technical Intensity %",
        "threshold_grid": [50, 55, 60, 65, 70],
        "horizon": 60,
        "direction": "above",
    },
}

TRAIN_FRACTION = 0.70
MIN_TRAIN_EVENTS = 4
MIN_TEST_EVENTS = 2


PLATFORM_NAME = "AI Infrastructure Operating Intelligence"
REPORT_DIR = BASE_DIR / "reports"
EXPECTATIONS_CSV = DATA_DIR / "consensus_expectations.csv"

OPERATING_INDEX_RULES = {
    "Capacity Buildout": {
        "categories": {
            "Data Center & Hardware": 0.40,
            "Cloud Infrastructure & SRE": 0.25,
            "AI & Machine Learning": 0.10,
        },
        "initiatives": {
            "Data Center Buildout": 0.15,
            "High-Performance Networking": 0.10,
        },
    },
    "Utilization Enablement": {
        "categories": {
            "Cloud Infrastructure & SRE": 0.25,
            "AI & Machine Learning": 0.30,
            "Customer Success & Solutions": 0.15,
            "Product & Design": 0.10,
        },
        "initiatives": {
            "Inference Platform": 0.10,
            "Storage & Data Platform": 0.05,
            "Cloud Control Plane": 0.05,
        },
    },
    "Commercialization": {
        "categories": {
            "Sales & Business Development": 0.40,
            "Customer Success & Solutions": 0.30,
            "Product & Design": 0.10,
        },
        "initiatives": {"Enterprise Commercialization": 0.20},
    },
}

EMAIL_SUBJECT_PREFIX = "[AI Infra Intelligence]"
SMTP_HOST_ENV = "AI_INFRA_SMTP_HOST"
SMTP_PORT_ENV = "AI_INFRA_SMTP_PORT"
SMTP_USER_ENV = "AI_INFRA_SMTP_USER"
SMTP_PASSWORD_ENV = "AI_INFRA_SMTP_PASSWORD"
EMAIL_FROM_ENV = "AI_INFRA_EMAIL_FROM"
EMAIL_TO_ENV = "AI_INFRA_EMAIL_TO"
EMAIL_USE_TLS_ENV = "AI_INFRA_EMAIL_USE_TLS"


HEALTH_DIR = DATA_DIR / "health"
BACKUP_DIR = DATA_DIR / "backups"
EXPORT_DIR = DATA_DIR / "exports"
PIPELINE_LOCK = DATA_DIR / "pipeline.lock"

MAX_COLLECTION_AGE_HOURS = 30
MAX_CONSECUTIVE_FAILURES = 2
MIN_EXPECTED_NBIS_JOBS = 25
MAX_DAILY_JOB_COUNT_CHANGE_PCT = 40.0
MIN_PEER_SUCCESS_RATE = 0.50
DATABASE_BACKUP_RETENTION_DAYS = 45

HTTP_RETRY_ATTEMPTS = 4
HTTP_RETRY_MIN_WAIT_SECONDS = 2
HTTP_RETRY_MAX_WAIT_SECONDS = 20


APP_VERSION = "6.6"
APP_NAME = "AI Infrastructure Relative Momentum Monitor"

WEEKLY_REPORT_WEEKDAY = 0  # Monday
ANOMALY_POSITIVE_GROWTH_PCT = 15.0
ANOMALY_POSITIVE_PEER_DIVERGENCE_PP = 10.0
ANOMALY_NEGATIVE_GROWTH_PCT = -10.0
ANOMALY_NEGATIVE_PEER_DIVERGENCE_PP = -8.0
ANOMALY_HISTORICAL_PERCENTILE_HIGH = 85.0
ANOMALY_HISTORICAL_PERCENTILE_LOW = 15.0
ANOMALY_MIN_DATA_QUALITY = 80.0
# Eight four-week growth readings take 12 weeks of snapshots.
ANOMALY_MIN_GROWTH_READINGS = 8

RELATIVE_MOMENTUM_WEIGHTS = {
    "peer_relative_growth": 0.35,
    "historical_percentile": 0.25,
    "acceleration": 0.20,
    "persistence": 0.10,
    "data_quality": 0.10,
}

OPERATING_METRIC_WEIGHTS = {
    "Capacity": 0.45,
    "Utilization": 0.30,
    "Commercial": 0.25,
}

TRADER_METRICS = [
    "Total",
    "Capacity",
    "Utilization",
    "Commercial",
    "Infrastructure",
    "AI / ML",
]

WEEKLY_REPORT_DIR = REPORT_DIR / "weekly"
MONTHLY_REPORT_DIR = REPORT_DIR / "monthly"

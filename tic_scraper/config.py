import os
import json
from dataclasses import dataclass

# Load Base URL from env or default
TIC_BASE_URL = os.getenv("TIC_BASE_URL", "https://utahbiology.supportsystem.com").rstrip('/')


DEFAULT_CONFIG_FILE = "config.json"

@dataclass
class PDFConfig:
    group_by: str = "none"
    custom_field: str = ""

@dataclass
class Config:
    pdf: PDFConfig

    @classmethod
    def load(cls, path: str = DEFAULT_CONFIG_FILE) -> 'Config':
        if not os.path.exists(path):
            return cls(pdf=PDFConfig())
        
        with open(path, 'r') as f:
            data = json.load(f)
            pdf_data = data.get("pdf", {})
            return cls(
                pdf=PDFConfig(
                    group_by=pdf_data.get("group_by", "none"),
                    custom_field=pdf_data.get("custom_field", "")
                )
            )

    def save(self, path: str = DEFAULT_CONFIG_FILE):
        with open(path, 'w') as f:
            json.dump({
                "pdf": {
                    "group_by": self.pdf.group_by,
                    "custom_field": self.pdf.custom_field
                }
            }, f, indent=4)

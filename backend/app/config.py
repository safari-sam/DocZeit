import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AzureSettings:
    docintel_endpoint: str
    docintel_key: str
    openai_endpoint: str
    openai_key: str
    deployment: str
    api_version: str | None
    demo_fallback: bool

    @classmethod
    def from_env(cls):
        return cls(
            os.getenv("AZURE_DOCINTEL_ENDPOINT", "").strip(),
            os.getenv("AZURE_DOCINTEL_KEY", ""),
            os.getenv("AZURE_OPENAI_ENDPOINT", "").strip(),
            os.getenv("AZURE_OPENAI_KEY", ""),
            os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1").strip() or "gpt-4.1",
            os.getenv("AZURE_OPENAI_API_VERSION", "").strip() or None,
            os.getenv("DEMO_FALLBACK", "false").lower() == "true",
        )

FHIR_BASE_URL = os.getenv("FHIR_BASE_URL", "http://fhir:8080/fhir")
DEMO_CONTEXT = {
    "practitioner": {"id": "prac-demo-1", "name": "Dr. Demo Clinician"},
    "patient": {"id": "pat-demo-1", "name": "Erika Mustermann", "birthDate": "1958-03-14", "case_number": "FALL-26-0001"},
}

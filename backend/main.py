from fastapi import FastAPI
from pydantic import BaseModel, Field

from backend.device_api import router

app = FastAPI(title="Aqua Monitor - local development", version="0.2.0")
app.include_router(router)


class DemoReading(BaseModel):
    temp_c: float = Field(ge=-5, le=60)
    ph: float = Field(ge=0, le=14)
    turb_pct: float = Field(ge=0, le=100)


@app.get("/health")
def health():
    return {"status": "ok", "environment": "development"}


@app.get("/demo/reading")
def demo_reading():
    return {"temp_c": 27.5, "ph": 7.2, "turb_pct": 20, "simulated": True}


@app.post("/demo/reading")
def preview_reading(reading: DemoReading):
    # validate and echo only; no storage or control
    return {"preview": reading.model_dump(), "stored": False, "simulated": True}

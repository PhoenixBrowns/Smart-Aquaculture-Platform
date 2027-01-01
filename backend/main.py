from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Aqua Monitor - local development", version="0.6.0")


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
    #validate and echo only; no storage or control
    return {"preview": reading.model_dump(), "stored": False, "simulated": True}


from backend.device_api import router
app.include_router(router)

from backend.sync_api import router as sync_router
app.include_router(sync_router)

from backend.command_api import router as command_router
app.include_router(command_router)

from backend.event_api import router as event_router
app.include_router(event_router)

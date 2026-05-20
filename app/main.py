from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes.chat_controller import router as chat_router
from app.api.routes.etl_controller import router as etl_router
from app.services.logging_service import get_logger
from dotenv import load_dotenv

load_dotenv()

app = FastAPI()
logger = get_logger(__name__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(etl_router)


@app.get("/ping")
async def health_check():
    return {"status": "ok"}

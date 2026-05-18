from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError
from app.core.database import get_db
from sqlalchemy import text
from app.api.routes.etl_controller import router as etl_router
from app.api.routes.chat_controller import router as chat_router
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi import Request
from app.schemas.response import V2ErrorResponse
from starlette.status import HTTP_400_BAD_REQUEST
from app.services.logging_service import get_logger

from dotenv import load_dotenv
load_dotenv()

app = FastAPI()

logger = get_logger(__name__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(etl_router)
app.include_router(chat_router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError):
    first_error = exc.errors()[0]
    loc = first_error.get("loc", [])
    field = loc[-1] if loc else "field"
    msg = first_error.get("msg", "")
    if "required" in msg:
        message = f'"{field}" is required'
    else:
        message = msg
    return JSONResponse(
        status_code=HTTP_400_BAD_REQUEST,
        content=V2ErrorResponse(
            is_error=True,
            status_code=400,
            message=message
        ).dict()
    )


@app.get("/ping")
async def health_check():
    try:
        async with get_db() as db:
            await db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except OperationalError as e:
        raise HTTPException(status_code=500, detail=f"Database connection failed: {str(e)}")

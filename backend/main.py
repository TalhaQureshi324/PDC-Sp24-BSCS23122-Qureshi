from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from database import engine, Base
from config import STUDENT_ID
from routers import webhooks, subscriptions
from services.retry_worker import worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: create tables + start retry worker
    Base.metadata.create_all(bind=engine)
    worker.start()
    yield
    # Shutdown: stop worker
    worker.stop()


app = FastAPI(title="StudySync Resilient Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def student_id_header(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Student-ID"] = STUDENT_ID
    return response


app.include_router(webhooks.router, prefix="/webhooks", tags=["webhooks"])
app.include_router(subscriptions.router, prefix="/subscriptions", tags=["subscriptions"])


@app.get("/health")
def health_check():
    return {"status": "ok", "student_id": STUDENT_ID}

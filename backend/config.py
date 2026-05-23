import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./studysync.db")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
RETRY_DELAY_SECONDS = int(os.getenv("RETRY_DELAY_SECONDS", "2"))
STUDENT_ID = "BSCS23122"

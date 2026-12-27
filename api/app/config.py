import os
from dotenv import load_dotenv

load_dotenv()

GCP_PROJECT_ID = os.environ["GCP_PROJECT_ID"]
GCS_IMAGES_BUCKET = os.environ["GCS_IMAGES_BUCKET"]
GCS_REPORTS_BUCKET = os.environ["GCS_REPORTS_BUCKET"]

SIGNING_SERVICE_ACCOUNT = os.environ["SIGNING_SERVICE_ACCOUNT"]
EMPLOYEE_TOKEN = os.environ["EMPLOYEE_TOKEN"]
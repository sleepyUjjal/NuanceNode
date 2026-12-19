import json
import logging
import os
import random
import re
import redis
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from typing import List
import dotenv

from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from google.auth.exceptions import GoogleAuthError, TransportError

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, HTMLResponse
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text
from jose import jwt, JWTError
from sqlalchemy.orm import Session

try:
    from . import models, schemas
    from .database import engine, get_db
    from .middleware import register_all_middleware
    from .middleware.rate_limiter import limiter
    from . import web_spa
    from .services import docs_service, link_service, llm_service, pdf_service, share_service, stats_service, storage_service, user_service, email_service, health_service
    from .services.user_service import ALGORITHM, SECRET_KEY
except ImportError:
    import models, schemas
    from database import engine, get_db
    from middleware import register_all_middleware
    from middleware.rate_limiter import limiter
    import web_spa
    from services import docs_service, link_service, llm_service, pdf_service, share_service, stats_service, storage_service, user_service, email_service, health_service
    from services.user_service import ALGORITHM, SECRET_KEY

logger = logging.getLogger(__name__)


def init_database() -> None:
    try:
        models.Base.metadata.create_all(bind=engine)
    except SQLAlchemyError:
        logger.exception("Database initialization failed. The API will start, but DB-backed routes may fail.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    yield


app = FastAPI(lifespan=lifespan, **docs_service.get_app_docs_config())
docs_service.attach_custom_openapi(app)

dotenv.load_dotenv()  # Load environment variables from .env file
ALLOWED_ORIGINS_ENV = os.getenv("ALLOWED_ORIGINS", "")
allow_origins = [origin.strip() for origin in ALLOWED_ORIGINS_ENV.split(",")] if ALLOWED_ORIGINS_ENV else ["*"]

# CORS setup for frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins, 
    allow_credentials=True if "*" not in allow_origins else False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register all middleware (rate limiter, security headers, logging, etc.)
register_all_middleware(app)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def get_current_user(request: Request, token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    """Verify JWT and return current logged-in user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise credentials_exception

    # Store user ID on request state for per-user rate limiting
    request.state.current_user_id = user.id
    return user


# ---------------------------------------------------------
# HEALTH CHECK (ALB / uptime monitoring)
# ---------------------------------------------------------

@app.get("/health", tags=["Infrastructure"])
def health_check():
    """Lightweight health endpoint for ALB and uptime monitors."""
    return {"status": "ok", "message": "Server is alive"}

@app.get("/dbhealth", tags=["Infrastructure"])
def db_health_check(db: Session = Depends(get_db)):
    """Database health endpoint to keep Supabase alive."""
    try:
        results = health_service.complex_db_health_check(db)
        return {"status": "ok", "message": "Database is connected and responsive", "hash_results": results}
    except Exception as e:
        logger.exception("Database health check failed")
        raise HTTPException(status_code=503, detail="Database is unreachable")

@app.get("/redishealth", tags=["Infrastructure"])
def redis_health_check():
    """Redis database health endpoint to keep it pinged up."""
    redis_url = os.environ.get("REDIS_URL")
    if not redis_url:
        raise HTTPException(status_code=500, detail="REDIS_URL is not configured")
    try:
        with redis.Redis.from_url(redis_url) as r:
            r.ping()
        return {"status": "ok", "message": "Redis is connected and responsive"}
    except Exception as e:
        logger.exception("Redis health check failed")
        raise HTTPException(status_code=503, detail="Redis is unreachable")


# ---------------------------------------------------------
# AUTHENTICATION ROUTES
# ---------------------------------------------------------

@app.post("/register", response_model=schemas.UserResponse, status_code=status.HTTP_201_CREATED, tags=["Authentication"])
@limiter.limit("3/minute")
def register_user(request: Request, user: schemas.UserCreate, db: Session = Depends(get_db)):
    """Register a new user and send OTP."""
    existing_user = db.query(models.User).filter(models.User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email is already registered")
    
    # 1. Base User
    new_user = models.User(full_name=user.full_name, email=user.email, is_verified=False, auth_type="email")
    db.add(new_user)
    db.flush() # Get user ID
    
    # 2. Email Auth Credentials
    hashed_pwd = user_service.get_password_hash(user.password)
    otp_code = f"{random.randint(100000, 999999)}"
    otp_expires = datetime.utcnow() + timedelta(minutes=10)
    
    email_cred = models.EmailAuthCredential(
        user_id=new_user.id, 
        hashed_password=hashed_pwd,
        otp_code=otp_code,
        otp_expires_at=otp_expires
    )
    db.add(email_cred)
    db.commit()
    db.refresh(new_user)

    # 3. Send Email
    email_service.send_otp_email(new_user.email, otp_code)

    return new_user

@app.post("/verify-email", tags=["Authentication"])
@limiter.limit("5/minute")
def verify_email(request: Request, data: schemas.VerifyOTP, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == data.email).first()
    if not user or user.auth_type != "email":
        raise HTTPException(status_code=400, detail="Invalid user or auth method")
    
    if user.is_verified:
        return {"message": "Email already verified"}
    
    cred = db.query(models.EmailAuthCredential).filter(models.EmailAuthCredential.user_id == user.id).first()
    if not cred or cred.otp_code != data.otp or datetime.utcnow() > cred.otp_expires_at:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    
    user.is_verified = True
    cred.otp_code = None
    cred.otp_expires_at = None
    db.commit()
    
    auth_token = user_service.create_access_token(data={"sub": user.email, "name": user.full_name})
    return {"message": "Email verified successfully", "access_token": auth_token, "token_type": "bearer"}

@app.post("/login", response_model=schemas.Token, tags=["Authentication"])
@limiter.limit("5/minute")
def login_user(request: Request, user: schemas.UserLogin, db: Session = Depends(get_db)):
    """Authenticate user and return JWT."""
    db_user = db.query(models.User).filter(models.User.email == user.email).first()
    
    if not db_user or db_user.auth_type != "email":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
    
    cred = db.query(models.EmailAuthCredential).filter(models.EmailAuthCredential.user_id == db_user.id).first()
    if not cred or not user_service.verify_password(user.password, cred.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
        
    if not db_user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email first.")
    
    access_token = user_service.create_access_token(data={"sub": db_user.email, "name": db_user.full_name})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/auth/send-reset-otp", tags=["Authentication"])
@limiter.limit("5/minute")
def request_password_reset(request: Request, data: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.email == data.email).first()
    
    # Do not leak whether the email exists or not to prevent user enumeration
    if not db_user or db_user.auth_type != "email":
        return {"message": "If that email is registered, a reset link will be sent."}
    
    # Generate OTP
    otp_code = f"{random.randint(100000, 999999)}"
    otp_expires = datetime.utcnow() + timedelta(minutes=10)
    
    cred = db.query(models.EmailAuthCredential).filter(models.EmailAuthCredential.user_id == db_user.id).first()
    if cred:
        cred.otp_code = otp_code
        cred.otp_expires_at = otp_expires
        db.commit()
        email_service.send_password_reset_email(db_user.email, otp_code)
        
    return {"message": "If that email is registered, a reset link will be sent."}

@app.post("/auth/reset-password", tags=["Authentication"])
@limiter.limit("5/minute")
def reset_password(request: Request, data: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.email == data.email).first()
    if not db_user or db_user.auth_type != "email":
        raise HTTPException(status_code=400, detail="Invalid request")
        
    cred = db.query(models.EmailAuthCredential).filter(models.EmailAuthCredential.user_id == db_user.id).first()
    
    # Check OTP validity
    if not cred or cred.otp_code != data.otp or not cred.otp_expires_at or datetime.utcnow() > cred.otp_expires_at:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
        
    # Successfully verified OTP, update password
    cred.hashed_password = user_service.get_password_hash(data.new_password)
    cred.otp_code = None
    cred.otp_expires_at = None
    db.commit()
    
    return {"message": "Password successfully reset."}

@app.post("/auth/google", response_model=schemas.Token, tags=["Authentication"])
@limiter.limit("10/minute")
def google_auth(request: Request, data: schemas.GoogleLogin, db: Session = Depends(get_db)):
    """Verify a Google ID token and exchange it for a NuanceNode session."""
    google_client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip().strip('"').strip("'")
    if not google_client_id:
        logger.error("GOOGLE_CLIENT_ID is not configured")
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    try:
        idinfo = id_token.verify_oauth2_token(
            data.token,
            google_requests.Request(),
            google_client_id,
            clock_skew_in_seconds=60,
        )
    except TransportError as exc:
        logger.exception("Failed to fetch Google OAuth2 certificates: %s", exc)
        raise HTTPException(status_code=503, detail="Google sign-in is temporarily unavailable")
    except (ValueError, GoogleAuthError) as exc:
        logger.warning("Google rejected an ID token: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid Google identity token")

    email = idinfo.get('email')
    name = idinfo.get('name', '')
    google_id = idinfo.get('sub')
    email_verified = idinfo.get('email_verified')

    if not email or not google_id or email_verified is not True:
        raise HTTPException(status_code=400, detail="Incomplete profile data from Google")

    # Look up user
    db_user = db.query(models.User).filter(models.User.email == email).first()
    
    if db_user:
        if db_user.auth_type != "google":
            raise HTTPException(status_code=400, detail="Email already registered with a different method. Please login with your password.")
    else:
        # Create Google User
        db_user = models.User(full_name=name, email=email, is_verified=True, auth_type="google")
        db.add(db_user)
        db.flush()
        
        google_cred = models.GoogleAuthCredential(user_id=db_user.id, google_id=google_id)
        db.add(google_cred)
        db.commit()
        db.refresh(db_user)

    access_token = user_service.create_access_token(data={"sub": db_user.email, "name": db_user.full_name})
    return {"access_token": access_token, "token_type": "bearer"}


# ---------------------------------------------------------
# CORE AI ROUTES
# ---------------------------------------------------------

def _analysis_job_response(job: models.AnalysisJob, state: dict) -> dict:
    """Return a stable, small payload for a resumable analysis job."""
    done = state.get("stage") == llm_service.STAGE_DONE
    response = {
        "id": job.id,
        "claim": job.claim,
        "stage": state.get("stage", job.stage),
        "done": done,
    }
    if done:
        response["report"] = state.get("report")
        response["chat_id"] = state.get("chat_id")
        if state.get("chat_id"):
            response["pdf_download_link"] = link_service.get_pdf_download_link(state["chat_id"])
    return response


@app.post("/analysis-jobs", tags=["Analysis"], status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def create_analysis_job(
    request: Request,
    claim_request: schemas.ClaimRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a resumable analysis job without invoking the model yet."""
    state = llm_service.new_state(claim_request.claim)
    job = models.AnalysisJob(
        claim=claim_request.claim,
        stage=state["stage"],
        state=json.dumps(state),
        user_id=current_user.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return _analysis_job_response(job, state)


@app.post("/analysis-jobs/{job_id}/advance", tags=["Analysis"])
@limiter.limit("30/minute")
def advance_analysis_job(
    request: Request,
    job_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run one analysis stage and persist its result.

    Keeping each request to one model call avoids serverless request timeouts and
    lets a client resume safely after a refresh or transient network failure.
    """
    job = (
        db.query(models.AnalysisJob)
        .filter(models.AnalysisJob.id == job_id, models.AnalysisJob.user_id == current_user.id)
        .with_for_update()
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found")

    try:
        state = json.loads(job.state or "{}")
    except json.JSONDecodeError:
        logger.error("Analysis job %s has invalid state", job.id)
        raise HTTPException(status_code=500, detail="Analysis job state is invalid")

    if state.get("stage") != llm_service.STAGE_DONE:
        state = llm_service.run_stage(state, db=db, user_id=current_user.id)

    # A completed job is idempotent: create exactly one history entry even when
    # the browser retries the final request.
    if state.get("stage") == llm_service.STAGE_DONE and not state.get("chat_id"):
        # ``run_stage`` always supplies a report when it marks a job done. Keep
        # a defensive fallback here without starting a new multi-call analysis.
        report = state.get("report") or llm_service._default_verdict(
            job.claim, state.get("model") or llm_service.load_config().model
        )
        state["report"] = report
        new_chat = models.Chat(
            claim=job.claim,
            analysis_report=json.dumps(report),
            user_id=current_user.id,
        )
        db.add(new_chat)
        db.flush()
        state["chat_id"] = new_chat.id

    job.stage = state.get("stage", llm_service.STAGE_DONE)
    job.state = json.dumps(state)
    db.commit()
    db.refresh(job)
    return _analysis_job_response(job, state)

@app.post("/analyze-claim", tags=["Analysis"])
@limiter.limit("10/minute")
def analyze_claim(request: Request, claim_request: schemas.ClaimRequest, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Analyze a claim using LLM, save to DB, and return data + download link."""
    
    analysis_result = llm_service.analyze_claim_with_context_tree(
        claim_request.claim,
        db=db,
        user_id=current_user.id,
    )
    analysis_report_str = json.dumps(analysis_result)

    new_chat = models.Chat(
        claim=claim_request.claim,
        analysis_report=analysis_report_str,
        user_id=current_user.id
    )
    db.add(new_chat)
    db.commit()
    db.refresh(new_chat)

    pdf_url = link_service.get_pdf_download_link(new_chat.id)

    return {
        "id": new_chat.id,
        "claim": new_chat.claim,
        "report": analysis_result, 
        "pdf_download_link": pdf_url  
    }

@app.get("/report/{chat_id}/public", tags=["Reports"])
@limiter.limit("30/minute")
def get_public_report(request: Request, chat_id: str, db: Session = Depends(get_db)):
    """Fetch an unauthenticated read-only view of a report using its secure UUID."""
    chat = db.query(models.Chat).filter(models.Chat.id == chat_id).first()
    if not chat:
        raise HTTPException(status_code=404, detail="Shared report not found")
    return share_service.build_public_report(chat)

@app.get("/share/{chat_id}", response_class=HTMLResponse, tags=["Reports"])
def share_redirect(request: Request, chat_id: str, db: Session = Depends(get_db)):
    """Generate dynamic Open Graph tags for social crawlers and redirect users."""
    chat = db.query(models.Chat).filter(models.Chat.id == chat_id).first()
    if not chat:
        raise HTTPException(status_code=404, detail="Shared report not found")
    frontend_origin = share_service.resolve_frontend_origin(allow_origins, request.base_url)
    html = share_service.build_og_html(chat, str(request.url), frontend_origin)
    return HTMLResponse(content=html)

@app.get("/stats/me", tags=["Analytics"])
@limiter.limit("30/minute")
def get_user_stats(request: Request, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Return personal analytics for the logged-in user."""
    chats = db.query(models.Chat).filter(models.Chat.user_id == current_user.id).all()
    return stats_service.compute_user_stats(chats)

@app.get("/history", response_model=List[schemas.ChatHistoryResponse], tags=["History"])
@limiter.limit("30/minute")
def get_user_history(request: Request, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Fetch user's past analyzed claims."""
    return db.query(models.Chat).filter(models.Chat.user_id == current_user.id).order_by(models.Chat.created_at.desc()).all()

@app.delete("/history/{chat_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["History"])
@limiter.limit("20/minute")
def delete_chat(request: Request, chat_id: str, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete a chat from user's history."""
    chat = db.query(models.Chat).filter(models.Chat.id == chat_id, models.Chat.user_id == current_user.id).first()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found or unauthorized")

    if getattr(chat, "pdf_storage_path", None) and storage_service.is_storage_enabled():
        try:
            storage_service.remove_report_pdf(chat.pdf_storage_path)
        except Exception:
            logger.exception("Failed to remove PDF from Supabase Storage for chat_id=%s", chat_id)

    db.delete(chat)
    db.commit()
    return None


# ---------------------------------------------------------
# DOWNLOAD REPORT ROUTE
# ---------------------------------------------------------



@app.get("/report/{chat_id}/download", tags=["Reports"])
@limiter.limit("15/minute")
def download_pdf_report(
    request: Request,
    chat_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate and download a PDF report for a specific chat."""

    chat = db.query(models.Chat).filter(models.Chat.id == chat_id, models.Chat.user_id == current_user.id).first()
    if not chat:
        raise HTTPException(status_code=404, detail="Report not found or unauthorized")

    safe_claim = re.sub(r'[^a-zA-Z0-9]', '_', chat.claim)[:40].strip('_')
    filename = f"NuanceNode_Report_{safe_claim}.pdf"

    if getattr(chat, "pdf_storage_path", None) and storage_service.is_storage_enabled():
        try:
            pdf_bytes = storage_service.download_report_pdf(chat.pdf_storage_path)
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        except Exception:
            logger.exception("Failed to download PDF from Supabase Storage for chat_id=%s", chat_id)
    
    try:
        report_data = json.loads(chat.analysis_report)
    except Exception:
        raise HTTPException(status_code=500, detail="Stored report data is corrupted.")

    try:
        pdf_bytes = pdf_service.generate_pdf_bytes(chat.id, chat.claim, report_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate PDF: {str(e)}")

    if storage_service.is_storage_enabled():
        storage_path = getattr(chat, "pdf_storage_path", None) or storage_service.build_report_storage_path(current_user.id, chat.id)
        try:
            storage_service.upload_report_pdf(storage_path, pdf_bytes)
            if getattr(chat, "pdf_storage_path", None) != storage_path:
                chat.pdf_storage_path = storage_path
                db.add(chat)
                db.commit()
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        except Exception:
            logger.exception("Failed to upload PDF to Supabase Storage for chat_id=%s", chat_id)

    try:
        pdf_path = pdf_service.generate_pdf_report(chat.id, chat.claim, report_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to persist local PDF: {str(e)}")

    if not pdf_path.exists():
        raise HTTPException(status_code=500, detail="PDF generation failed")

    return FileResponse(
        path=pdf_path,
        filename=filename,
        media_type="application/pdf"
    )


@app.get("/openapi/download.json", tags=["Documentation"])
def download_openapi_json():
    return docs_service.build_openapi_json_response(app)


@app.get("/openapi/download.yaml", tags=["Documentation"])
def download_openapi_yaml():
    return docs_service.build_openapi_yaml_response(app)


# ---------------------------------------------------------
# SINGLE-CONTAINER FRONTEND
# ---------------------------------------------------------
# Registered last so the SPA fallback only sees paths no API route claimed.
web_spa.attach_spa(app)

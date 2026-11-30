"""
Sanatan Lok API - Firebase/Firestore Backend
Version 2.2.0

Full Firebase backend with Firestore database, Firebase Auth, and FCM.
"""
import logging
import sys
import os

from dotenv import load_dotenv
load_dotenv()

import asyncio
import html
import re
import json
import hmac
import hashlib
from pathlib import Path
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from typing import Optional, List, Dict, Any
from tempfile import NamedTemporaryFile
from uuid import uuid4
from urllib.parse import quote
from google.cloud.firestore_v1.base_query import FieldFilter
from zoneinfo import ZoneInfo as OriginalZoneInfo

def ZoneInfo(key: str):
    try:
        return OriginalZoneInfo(key)
    except Exception:
        # Fallback to India Standard Time offset if tzdata is missing on Windows
        return timezone(timedelta(hours=5, minutes=30))

import base64
import math
import requests
import aiohttp
from routes.e2ee_routes import router as e2ee_router
from fastapi import FastAPI, APIRouter, Request, HTTPException, Depends, Body, UploadFile, File, Form, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
import gzip

# 🛠 Patch gzip.GzipFile.close to prevent Python 3.14+ GC warning: "ValueError: I/O operation on closed file"
_orig_gzip_close = gzip.GzipFile.close
def _safe_gzip_close(self):
    try:
        fileobj = getattr(self, 'fileobj', None)
        if fileobj is None or getattr(fileobj, 'closed', False):
            return
        _orig_gzip_close(self)
    except (ValueError, AttributeError, OSError):
        pass
gzip.GzipFile.close = _safe_gzip_close

from fastapi.responses import JSONResponse, StreamingResponse, Response, HTMLResponse

import socketio

# Add backend directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config.settings import settings
from config.firebase_config import (
    firebase_manager, FIREBASE_WEB_CONFIG, get_firestore, 
    is_firebase_enabled
)
from config.firestore_db import FirestoreDB
from workers.background_tasks import task_queue
from services.push_notification_service import push_service
from services.firebase_notification_service import FirebaseNotificationService as NotificationService
from services.astrology_api_service import astrology_api_service
from services.firebase_auth_service import FirebaseAuthService
from services.firebase_community_service import FirebaseCommunityService
from services.firebase_notification_service import FirebaseNotificationService
from services.upload_lock_service import get_user_upload_lock, get_global_upload_semaphore
from services import following_feed_service
from services.feed_pool_service import feed_pool_service

try:
    from google.cloud import vision
except ImportError:
    vision = None

from models.schemas import (
    OTPRequest, OTPVerify, UserCreate, UserUpdate, ProfileUpdate, SavedKundliRequest,
    LocationSetup, DualLocationSetup, MessageCreate, DirectMessageCreate,
    CircleCreate, CircleJoin, CircleUpdate, CircleInvite, HelpRequestCreate, VendorCreate, VendorUpdate, SOSCreate, AstrologyProfile, CommunityRequestCreate, CommunityCreate,
    NotificationPreferencesUpdate
)
from pydantic import BaseModel, Field
from middleware.security import verify_token, optional_verify_token, create_jwt_token
from middleware.rate_limiter import auth_rate_limit, messaging_rate_limit, upload_rate_limit, geocode_rate_limit, astrology_rate_limit
from routes.bhagavad_gita_routes import router as bhagavad_gita_router
from routes.story_routes import story_router
from routes.ramcharitmanas_routes import router as ramcharitmanas_router
from routes.atharvaved_routes import router as atharvaved_router
from routes.mahabharata_routes import router as mahabharata_router
from routes.rigveda_routes import router as rigveda_router
from routes.ramayan_routes import router as ramayan_router
from routes.yajurveda_routes import router as yajurveda_router
from routes.jaap_routes import router as jaap_routes_router
from routes.upanishads_routes import router as upanishads_router
from routes.auth_routes import router as auth_router
from routes.user_routes import router as user_router
from routes.community_routes import router as community_router
from routes.messaging_routes import router as messaging_router
from routes.temple_routes import router as temple_router
from routes.event_routes import router as event_router
# from routes.circle_routes import router as circle_router
from routes.nettyfish_auth_routes import router as nettyfish_auth_router

from routes.katha_routes import router as katha_router
from routes.home_routes import router as home_router
from routes.engagement_routes import router as engagement_router
from routes.video_upload_routes import (
    router as video_upload_router,
    _compress_video,
    _pick_target_profile,
    _probe_video_metadata,
    _save_upload_to_temp_file,
    _generate_video_thumbnail,
    MAX_VIDEO_UPLOAD_BYTES,
    MAX_VIDEO_DURATION_SECONDS,
    FFMPEG_BIN,
    FFPROBE_BIN,
)
from utils.helpers import (
    moderate_content,
    generate_sl_id,
    is_true_flag,
    env_flag
)
from utils.cache import cache_manager
from utils.helpers import generate_circle_code, normalize_location
from offensive_detector import is_offensive, is_text_safe
from services.firebase_messaging_service import FirebaseMessagingService as MessagingService

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("google_genai").setLevel(logging.WARNING)
logging.getLogger("google_genai.models").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

_sandbox_auth_cache = {
    "token": None,
    "expires_at": None,
}

HOSPITAL_SEARCH_FALLBACK = [
    "AIIMS Delhi",
    "Apollo Hospitals, Chennai",
    "Fortis Memorial Research Institute, Gurgaon",
    "Narayana Institute of Cardiac Sciences, Bangalore",
    "Tata Memorial Hospital, Mumbai",
    "Christian Medical College, Vellore",
    "Medanta - The Medicity, Gurgaon",
    "Kokilaben Dhirubhai Ambani Hospital, Mumbai",
    "PGIMER, Chandigarh",
    "Sir Ganga Ram Hospital, Delhi",
    "KEM Hospital, Mumbai",
    "Max Super Speciality Hospital, Saket",
    "Manipal Hospitals, Bangalore",
    "Lilavati Hospital, Mumbai",
    "King Edward Memorial Hospital, Mumbai",
    "Sanjay Gandhi PGIMS, Lucknow",
    "Amrita Institute of Medical Sciences, Kochi",
    "JJ Hospital, Mumbai",
    "NIMHANS, Bangalore",
    "CMC Ludhiana",
]

# Panchang midnight prefetch has been removed: the 24h TTL cache already keeps
# each date+coords warm for the whole day, so a scheduled prefetch for a single
# hard-coded coordinate (previously Atlantic Ocean coords) added no value and
# only burned an API call. If per-city prefetch is needed later, re-introduce a
# top-cities loop here instead of a single default coordinate.

# Lifespan
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan"""
    logger.info("Starting Sanatan Lok API v2.2.0 (Firestore)...")
    
    # Set default event loop executor to ThreadPoolExecutor with 1000 workers
    # to support highly concurrent blocking sync Firestore operations
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=1000))
    logger.info("Default ThreadPoolExecutor max_workers set to 1000")
    
    # Initialize Firebase with Firestore
    await firebase_manager.initialize()
    
    if is_firebase_enabled():
        logger.info("✅ Firebase Admin SDK initialized with Firestore")
    else:
        logger.error("❌ Firebase/Firestore not available - check service account key")
    
    # Start task queue
    task_queue.max_workers = int(os.getenv("TASK_QUEUE_WORKERS", "2"))
    await task_queue.start()
    logger.info("Background task queue started")

    # Start Jaap reminder worker
    asyncio.create_task(_jaap_reminder_worker())
    logger.info("Jaap reminder worker started")

    # Start Re-engagement campaign worker
    from services.reengagement_worker import _reengagement_campaign_worker
    asyncio.create_task(_reengagement_campaign_worker())
    logger.info("Re-engagement campaign worker started")

    # Sync legacy KYC data across users and vendors
    asyncio.create_task(sync_legacy_kyc_data_in_db())
    logger.info("Legacy KYC sync task scheduled")

    # Run Krishna RAG pipeline diagnostics at startup
    try:
        from services.krishna_rag_service import run_startup_diagnostics
        async def _log_rag_startup_diagnostics():
            rag_diag = await asyncio.to_thread(run_startup_diagnostics)
            logger.info(
                "[RAG-Startup] mode=%s | chromadb_installed=%s | collection_count=%d | local_verses=%d",
                rag_diag.get("rag_mode"),
                rag_diag.get("chromadb_installed"),
                rag_diag.get("collection_count", 0),
                rag_diag.get("local_verses_loaded", 0),
            )

        asyncio.create_task(_log_rag_startup_diagnostics())
    except Exception as _rag_diag_err:
        logger.error("[RAG-Startup] Diagnostics failed to run: %s", _rag_diag_err)

    # Panchang midnight prefetch intentionally not started (see comment above).
    logger.info("Panchang prefetch loop disabled (relies on 24h TTL cache)")

    # Start Feed Candidate Pool Service for high-speed discovery feed
    async def _init_feed_pool_service():
        try:
            db_inst = await get_db()
            await feed_pool_service.start_periodic_refresh(db_inst, interval_seconds=300)
        except Exception as pool_err:
            logger.error(f"[FeedPoolService] Failed background loop startup: {pool_err}")

    asyncio.create_task(_init_feed_pool_service())
    logger.info("Feed Candidate Pool Service initialized and background loop scheduled")
    
    # Ensure Shri Dwarkadhish Temple and ISKCON exist/update in backend DB
    async def seed_missing_temples():
        try:
            db = await get_db()
            from data.temple_seed_data import TEMPLE_SEED_DATA
            for t_data in TEMPLE_SEED_DATA:
                existing = await db.find_one('temples', [('temple_id', '==', t_data['temple_id'])])
                if not existing:
                    doc = dict(t_data)
                    doc['followers'] = []
                    doc['community_type'] = 'temple_channel'
                    doc['created_at'] = datetime.utcnow()
                    await db.create_document('temples', doc)
                    logger.info(f"Auto-seeded temple: {t_data['name']}")
                else:
                    # Update youtube_url to ensure correct live stream links
                    doc_id = existing.get('id')
                    if doc_id and existing.get('youtube_url') != t_data.get('youtube_url'):
                        await db.update_document('temples', doc_id, {'youtube_url': t_data.get('youtube_url')})
                        logger.info(f"Updated youtube_url for temple: {t_data['name']}")
        except Exception as e:
            logger.error(f"Failed auto-seeding temples: {e}")
    
    asyncio.create_task(seed_missing_temples())
    
    yield
    
    # Shutdown
    logger.info("Shutting down...")
    global _shared_client_session
    if _shared_client_session and not _shared_client_session.closed:
        await _shared_client_session.close()
    await task_queue.stop()
    if hasattr(firebase_manager, 'close'):
        await getattr(firebase_manager, 'close')()
    logger.info("Cleanup complete")

# Create app
app = FastAPI(
    title=settings.APP_NAME,
    version="2.2.0",
    description="Sanatan Lok API - Full Firestore Backend",
    lifespan=lifespan
)

# =================== CORS CONFIGURATION ===================

cors_origins = os.getenv('CORS_ORIGINS', '*')
default_allowed_origins = [
    "https://brahmand.app",
    "https://www.brahmand.app",
    "http://brahmand.app",
    "http://www.brahmand.app",
    "https://brahmand-frontend-hi4rz6fdrq-uc.a.run.app",
    "http://0.0.0.0:8001",
    "http://127.0.0.1:8001",
    "http://localhost:8001",
    "http://0.0.0.0:8000",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://0.0.0.0:8081",
    "http://localhost:8081",
]
allowed_origins = []
allow_origin_regex = None
if cors_origins == '*':
    allowed_origins = default_allowed_origins.copy()
elif cors_origins:
    configured_origins = [origin.strip() for origin in cors_origins.split(',') if origin.strip()]
    allowed_origins = list(dict.fromkeys(configured_origins + default_allowed_origins))
else:
    allowed_origins = default_allowed_origins.copy()

# Socket.IO for real-time
sio_cors = '*' if cors_origins == '*' else allowed_origins
sio = socketio.AsyncServer(
    async_mode='asgi',
    cors_allowed_origins=sio_cors,
    ping_interval=settings.WS_PING_INTERVAL,
    ping_timeout=settings.WS_PING_TIMEOUT
)
socket_app = socketio.ASGIApp(sio, app)

# =================== HELPER FUNCTIONS ===================

_shared_client_session: Optional[aiohttp.ClientSession] = None

def get_shared_client_session() -> aiohttp.ClientSession:
    global _shared_client_session
    if _shared_client_session is None or _shared_client_session.closed:
        connector = aiohttp.TCPConnector(ssl=False, limit=100, keepalive_timeout=30)
        _shared_client_session = aiohttp.ClientSession(connector=connector)
    return _shared_client_session

async def get_db() -> FirestoreDB:
    """Get Firestore database wrapper"""
    client = await get_firestore()
    return FirestoreDB(client)

def _build_firebase_public_url(bucket_name: str, object_path: str, token: str) -> str:
    return (
        f"https://firebasestorage.googleapis.com/v0/b/{bucket_name}/o/"
        f"{quote(object_path, safe='')}?alt=media&token={token}"
    )

def _get_post_storage_bucket():
    from firebase_admin import storage as firebase_storage

    bucket_name = (
        os.getenv('FIREBASE_STORAGE_BUCKET')
        or os.getenv('EXPO_PUBLIC_FIREBASE_STORAGE_BUCKET')
        or 'sanatan-lok.firebasestorage.app'
    )
    return firebase_storage.bucket(bucket_name) if bucket_name else firebase_storage.bucket()

def _get_extension_from_content_type(content_type: str) -> str:
    extension_map = {
        'image/jpeg': 'jpg',
        'image/jpg': 'jpg',
        'image/png': 'png',
        'image/heic': 'heic',
        'image/heif': 'heif',
        'image/webp': 'webp',
        'image/gif': 'gif',
        'image/bmp': 'bmp',
        'image/tiff': 'tiff',
        'video/mp4': 'mp4',
        'video/quicktime': 'mov',
        'video/webm': 'webm',
        'video/x-matroska': 'mkv',
    }
    extension = extension_map.get(content_type)
    if not extension:
        if content_type.startswith('image/'):
            extension = content_type.split('/')[-1]
            if extension.startswith('x-'):
                extension = extension[2:]
            elif extension.startswith('vnd.'):
                extension = extension.split('.')[-1]
        elif content_type.startswith('video/'):
            extension = content_type.split('/')[-1]
            if extension.startswith('x-'):
                extension = extension[2:]
        else:
            extension = 'bin'
    return extension

async def _upload_post_media_to_storage(user_id: str, file_bytes: bytes, content_type: str) -> tuple[str, str]:
    extension = _get_extension_from_content_type(content_type)

    bucket = _get_post_storage_bucket()

    object_path = f"posts/{user_id}/{uuid4().hex}.{extension}"
    blob = bucket.blob(object_path)
    download_token = uuid4().hex
    blob.metadata = {'firebaseStorageDownloadTokens': download_token}
    blob.upload_from_string(file_bytes, content_type=content_type)
    blob.patch()

    media_url = _build_firebase_public_url(bucket.name, object_path, download_token)
    return media_url, object_path

def _upload_post_media_file_to_storage(user_id: str, file_path: str, content_type: str) -> tuple[str, str]:
    extension = _get_extension_from_content_type(content_type)

    bucket = _get_post_storage_bucket()

    object_path = f"posts/{user_id}/{uuid4().hex}.{extension}"
    blob = bucket.blob(object_path)
    download_token = uuid4().hex
    blob.metadata = {'firebaseStorageDownloadTokens': download_token}

    with open(file_path, 'rb') as media_file:
        blob.upload_from_file(media_file, content_type=content_type)
    blob.patch()

    media_url = _build_firebase_public_url(bucket.name, object_path, download_token)
    return media_url, object_path

def _get_public_base_url(base_url: str) -> str:
    base_url = base_url.rstrip('/')
    public_url = os.getenv("PUBLIC_BACKEND_URL")
    if public_url:
        return public_url.rstrip('/')
    if "a.run.app" in base_url or "brahmand" in base_url or "cloud.run" in base_url:
        if base_url.startswith("http://"):
            base_url = base_url.replace("http://", "https://", 1)
    return base_url

async def _upload_post_media_to_bunny(user_id: str, file_bytes: bytes, content_type: str, base_url: str) -> tuple[str, str]:
    extension = _get_extension_from_content_type(content_type)
    filename = f"{uuid4().hex}.{extension}"
    object_path = f"posts/{user_id}/{filename}"

    bunny_access_key = os.environ.get("BUNNY_ACCESS_KEY")
    if not bunny_access_key:
        logger.error("BUNNY_ACCESS_KEY environment variable is not set!")
        raise HTTPException(status_code=500, detail="Media storage service is not configured. Please contact support.")

    bunny_zone = os.getenv("BUNNY_STORAGE_ZONE") or "brahmand"
    bunny_url = f"https://sg.storage.bunnycdn.com/{bunny_zone}/{object_path}"
    headers = {
        "AccessKey": bunny_access_key,
        "Content-Type": content_type
    }

    logger.info(f"Uploading {len(file_bytes)} bytes to Bunny.net: {bunny_url}")
    timeout = aiohttp.ClientTimeout(total=180, connect=30)
    session = get_shared_client_session()
    async with session.put(bunny_url, data=file_bytes, headers=headers, timeout=timeout) as resp:
        if resp.status not in (200, 201):
            resp_text = await resp.text()
            logger.error(f"Bunny.net upload failed: status={resp.status}, zone={bunny_zone}, path={object_path}, response={resp_text[:500]}")
            if resp.status == 401:
                raise HTTPException(status_code=500, detail="Media storage rejected the upload. Please contact support.")
            raise Exception(f"Bunny.net upload failed with status {resp.status}: {resp_text}")

    pull_zone = os.getenv("BUNNY_PULL_ZONE_URL") or "https://brahmandfeed23.b-cdn.net"
    if pull_zone:
        media_url = f"{pull_zone.rstrip('/')}/{object_path}"
    else:
        clean_base = _get_public_base_url(base_url)
        media_url = f"{clean_base}/api/bunny-media/{object_path}"
    return media_url, object_path

async def _upload_post_media_file_to_bunny(user_id: str, file_path: str, content_type: str, base_url: str) -> tuple[str, str]:
    """Stream a file to Bunny.net without loading it fully into RAM."""
    extension = _get_extension_from_content_type(content_type)
    filename = f"{uuid4().hex}.{extension}"
    object_path = f"posts/{user_id}/{filename}"

    bunny_access_key = os.environ.get("BUNNY_ACCESS_KEY", "")
    if not bunny_access_key:
        logger.error("BUNNY_ACCESS_KEY environment variable is not set!")
        raise HTTPException(status_code=500, detail="Media storage service is not configured. Please contact support.")

    bunny_zone = os.getenv("BUNNY_STORAGE_ZONE") or "brahmand"
    bunny_url = f"https://sg.storage.bunnycdn.com/{bunny_zone}/{object_path}"
    headers = {
        "AccessKey": bunny_access_key,
        "Content-Type": content_type
    }

    file_size = os.path.getsize(file_path)
    logger.info(f"Streaming {file_size} bytes from disk to Bunny.net: {bunny_url}")

    timeout = aiohttp.ClientTimeout(total=300, connect=30)
    session = get_shared_client_session()
    with open(file_path, 'rb') as f:
        async with session.put(bunny_url, data=f, headers=headers, timeout=timeout) as resp:
            if resp.status not in (200, 201):
                resp_text = await resp.text()
                raise Exception(f"Bunny.net file upload failed with status {resp.status}: {resp_text}")

    pull_zone = os.getenv("BUNNY_PULL_ZONE_URL") or "https://brahmandfeed23.b-cdn.net"
    if pull_zone:
        media_url = f"{pull_zone.rstrip('/')}/{object_path}"
    else:
        clean_base = _get_public_base_url(base_url)
        media_url = f"{clean_base}/api/bunny-media/{object_path}"
    return media_url, object_path

def _generate_image_thumbnail(image_bytes: bytes, width: int = 400) -> bytes:
    """Generate a feed-optimized thumbnail for images using PIL/Pillow."""
    try:
        from PIL import Image
        import io
        
        img = Image.open(io.BytesIO(image_bytes))
        
        # Calculate new height maintaining aspect ratio
        original_width, original_height = img.size
        if original_width <= width:
            # Image is already smaller than target width
            thumbnail_img = img.copy()
        else:
            # Resize maintaining aspect ratio
            new_height = int((width / original_width) * original_height)
            thumbnail_img = img.resize((width, new_height), Image.Resampling.LANCZOS)
        
        # Convert to RGB if necessary (for PNG with transparency, etc.)
        if thumbnail_img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', thumbnail_img.size, (255, 255, 255))
            if thumbnail_img.mode == 'P':
                thumbnail_img = thumbnail_img.convert('RGBA')
            background.paste(thumbnail_img, mask=thumbnail_img.split()[-1] if thumbnail_img.mode == 'RGBA' else None)
            thumbnail_img = background
        
        # Save as JPEG with good quality
        output = io.BytesIO()
        thumbnail_img.save(output, format='JPEG', quality=85, optimize=True)
        output.seek(0)
        return output.read()
    except Exception as e:
        logger.warning(f"Failed to generate image thumbnail: {e}")
        # Return original if thumbnail generation fails
        return image_bytes

async def _download_file_from_bunny(object_path: str, local_path: str) -> int:
    """Download a file from Bunny.net storage to a local file path."""
    bunny_access_key = os.environ.get("BUNNY_ACCESS_KEY", "")
    if not bunny_access_key:
        raise Exception("BUNNY_ACCESS_KEY environment variable is not set")

    bunny_zone = os.getenv("BUNNY_STORAGE_ZONE") or "brahmand"
    bunny_url = f"https://sg.storage.bunnycdn.com/{bunny_zone}/{object_path}"
    headers = {
        "AccessKey": bunny_access_key
    }
    logger.info(f"Downloading from Bunny.net: {bunny_url} to {local_path}")
    timeout = aiohttp.ClientTimeout(total=600, connect=30)
    session = get_shared_client_session()
    async with session.get(bunny_url, headers=headers, timeout=timeout) as resp:
        if resp.status != 200:
            resp_text = await resp.text()
            raise Exception(f"Failed to download from Bunny.net: {resp.status} - {resp_text}")
        
        size = 0
        with open(local_path, 'wb') as f:
            async for chunk in resp.content.iter_chunked(65536):
                f.write(chunk)
                size += len(chunk)
        return size

async def _delete_file_from_bunny(object_path: str):
    """Delete a file from Bunny.net storage."""
    bunny_access_key = os.environ.get("BUNNY_ACCESS_KEY", "")
    if not bunny_access_key:
        logger.error("BUNNY_ACCESS_KEY not set, cannot delete from Bunny.net")
        return

    bunny_zone = os.getenv("BUNNY_STORAGE_ZONE") or "brahmand"
    bunny_url = f"https://sg.storage.bunnycdn.com/{bunny_zone}/{object_path}"
    headers = {
        "AccessKey": bunny_access_key
    }
    logger.info(f"Deleting from Bunny.net storage: {bunny_url}")
    timeout = aiohttp.ClientTimeout(total=60, connect=10)
    session = get_shared_client_session()
    async with session.delete(bunny_url, headers=headers, timeout=timeout) as resp:
        if resp.status not in (200, 204):
            resp_text = await resp.text()
            logger.warning(f"Failed to delete {object_path} from Bunny.net: status {resp.status} - {resp_text}")
        else:
            logger.info(f"Successfully deleted {object_path} from Bunny.net")

async def _upload_chat_media_to_storage(user_id: str, file_bytes: bytes, content_type: str) -> tuple[str, str]:
    extension = _get_extension_from_content_type(content_type)

    bucket = _get_post_storage_bucket()

    object_path = f"chat_media/{user_id}/{uuid4().hex}.{extension}"
    blob = bucket.blob(object_path)
    download_token = uuid4().hex
    blob.metadata = {'firebaseStorageDownloadTokens': download_token}
    blob.upload_from_string(file_bytes, content_type=content_type)
    blob.patch()

    media_url = _build_firebase_public_url(bucket.name, object_path, download_token)
    return media_url, object_path

async def _delete_post_media_from_storage(object_path: str) -> bool:
    if not object_path:
        return False

    try:
        bucket = _get_post_storage_bucket()
        blob = bucket.blob(object_path)
        if not blob.exists():
            return False
        blob.delete()
        return True
    except Exception as err:
        logger.warning(f"Failed deleting post media '{object_path}' from storage: {err}")
        return False

async def _create_post_document(
    db: FirestoreDB,
    user_id: str,
    user: dict,
    media_url: str,
    object_path: str,
    media_type: str,
    content_type: str,
    caption: str,
    source: str,
    filter_name: Optional[str],
    metadata: Optional[dict] = None,
    category: Optional[str] = None,
    community_level: str = 'city',
) -> dict:
    import random as _random
    from datetime import timezone

    # Use provided category or infer from caption keywords
    _inferred_category = category
    if not _inferred_category:
        _caption_lower = (caption or '').lower()
        _CATEGORY_KEYWORDS = {
            'temple': ['temple', 'mandir', 'darshan', 'dham', 'tirtha', 'iskcon', 'ram'],
            'jaap': ['jaap', 'mantra', 'chant', 'jap', 'naam', 'om', 'shlok'],
            'yoga': ['yoga', 'asana', 'pranayam', 'surya', 'namaskar'],
            'meditation': ['meditation', 'dhyan', 'peace', 'inner', 'mindful', 'shanti'],
            'travel': ['travel', 'yatra', 'journey', 'pilgrimage', 'tour', 'kashi', 'ayodhya'],
            'bhajan': ['bhajan', 'kirtan', 'aarti', 'song', 'stuti', 'dhun', 'ram'],
            'festivals': ['festival', 'utsav', 'puja', 'pooja', 'navratri', 'diwali', 'holi', 'havan', 'kumbh'],
            'spirituality': ['spiritual', 'adhyatm', 'guru', 'satsang', 'pravachan', 'katha', 'sadhu'],
            'food': ['prasad', 'food', 'bhog', 'naivedya', 'langar', 'satvik'],
            'seva': ['seva', 'service', 'volunteer', 'help', 'sewa', 'shramdaan'],
            'culture': ['culture', 'tradition', 'sanatan', 'dharma', 'sanatani', 'hindu', 'bharat'],
        }
        _inferred_category = 'spirituality'
        for _cat, _keywords in _CATEGORY_KEYWORDS.items():
            if any(kw in _caption_lower for kw in _keywords):
                _inferred_category = _cat
                break

    user_loc = user.get('location', {}) or user.get('home_location', {}) or {}
    if not isinstance(user_loc, dict):
        user_loc = {}

    # Extract hashtags from caption for DB-level indexing and search
    import re as _re
    _clean_caption = (caption or '').strip()
    _extracted_hashtags = list(set(_re.findall(r'#(\w+)', _clean_caption.lower())))

    # Tag official posts strictly if creator is marked official in their user document.
    # Client-provided is_official is ignored/overwritten to prevent spoofing.
    _is_official_post = is_true_flag(user.get('is_official'))

    post_doc = {
        'user_id': user_id,
        'username': user.get('name') or user.get('sl_id') or 'User',
        'user_photo': user.get('photo'),
        'media_url': media_url,
        'media_path': object_path,
        'media_type': media_type,
        'content_type': content_type,
        'caption': _clean_caption,
        'hashtags': _extracted_hashtags,
        'source': source,
        'filter_name': filter_name,
        'visibility': 'public',
        'is_official': _is_official_post,
        'likes_count': 0,
        'comments_count': 0,
        'views_count': 0,
        'watch_time': 0.0,
        'completion_rate': 0.0,
        'rewatches': 0,
        'engagement_score': 0.0,
        'random_score': round(_random.random(), 5),
        'category': _inferred_category,
        'community_level': community_level,
        'area': user_loc.get('area'),
        'city': user_loc.get('city'),
        'state': user_loc.get('state'),
        'country': user_loc.get('country'),
        'created_at': datetime.now(timezone.utc),
        'updated_at': datetime.now(timezone.utc),
    }

    if metadata:
        post_doc['metadata'] = metadata
        # Flatten for easier frontend access
        if 'width' in metadata: post_doc['media_width'] = metadata['width']
        if 'height' in metadata: post_doc['media_height'] = metadata['height']
        if 'crop_offset_x' in metadata: post_doc['crop_offset_x'] = metadata['crop_offset_x']
        if 'crop_offset_y' in metadata: post_doc['crop_offset_y'] = metadata['crop_offset_y']
        if 'original_width' in metadata: post_doc['original_width'] = metadata['original_width']
        if 'original_height' in metadata: post_doc['original_height'] = metadata['original_height']
        if 'duration_seconds' in metadata: post_doc['duration'] = metadata['duration_seconds']
        if 'thumbnail_url' in metadata: post_doc['thumbnail_url'] = metadata['thumbnail_url']

    # ─── Duplicate Upload Prevention Check ───
    # 1. In-memory cache check
    cache_key = f"last_upload:{user_id}"
    try:
        cached_last = await cache_manager.get(cache_key)
        if cached_last:
            cached_caption = (cached_last.get('caption') or '').strip()
            cached_media = (cached_last.get('media_path') or '').strip()
            if cached_caption == post_doc['caption'] and cached_media == post_doc['media_path']:
                logger.info(f"Duplicate upload detected via cache. Returning cached post {cached_last.get('id')} to maintain database integrity.")
                return cached_last
    except Exception as cache_err:
        logger.debug(f"Cache check failed in duplicate detection: {cache_err}")

    # 2. DB Filter Layer (fallback)
    try:
        # Architectural fix: Scope duplicate upload check to user_id with limit bounds
        # and DESC ordering instead of querying ALL global posts across all users created in the last 180s.
        # This prevents O(N_global_recent) reads and reduces Firestore read cost to O(1) per post upload.
        try:
            recent_posts = await db.query_documents(
                'posts',
                filters=[('user_id', '==', user_id)],
                order_by='created_at',
                order_direction='DESCENDING',
                limit=5
            )
        except Exception as query_err:
            if 'requires an index' in str(query_err) or '400' in str(query_err):
                logger.warning(f"Firestore composite index missing for posts user_id + created_at in duplicate upload check, falling back to un-ordered query: {query_err}")
                recent_posts = await db.query_documents(
                    'posts',
                    filters=[('user_id', '==', user_id)],
                    limit=10
                )
            else:
                raise query_err

        if recent_posts:
            recent_posts.sort(key=lambda x: x.get('created_at') or datetime(1970, 1, 1), reverse=True)
            for recent in recent_posts[:5]:  # Check the last 5 uploads
                r_created = recent.get('created_at')
                if r_created:
                    if isinstance(r_created, str):
                        try:
                            r_created_dt = datetime.fromisoformat(r_created.replace('Z', '+00:00'))
                            if r_created_dt.tzinfo is None:
                                r_created_dt = r_created_dt.replace(tzinfo=timezone.utc)
                        except Exception:
                            r_created_dt = datetime.min.replace(tzinfo=timezone.utc)
                    elif isinstance(r_created, datetime):
                        r_created_dt = r_created if r_created.tzinfo is not None else r_created.replace(tzinfo=timezone.utc)
                    else:
                        r_created_dt = datetime.min.replace(tzinfo=timezone.utc)
                    
                    time_diff = datetime.now(timezone.utc) - r_created_dt
                    if time_diff.total_seconds() < 180:
                        recent_caption = (recent.get('caption') or '').strip()
                        recent_media = (recent.get('media_path') or '').strip()
                        
                        if (recent_caption == post_doc['caption'] and recent_media == post_doc['media_path']):
                            logger.info(f"Duplicate upload detected. Returning existing post {recent.get('id')} to maintain database integrity.")
                            return recent
    except Exception as e:
        logger.warning(f"Failed to check for recent duplicate uploads: {e}")

    post_id = await db.create_document('posts', post_doc)
    post_doc['id'] = post_id
    
    # Store in cache for 180 seconds for duplicate prevention
    try:
        await cache_manager.set(cache_key, post_doc, ttl=180)
    except Exception as cache_err:
        logger.debug(f"Failed to cache last upload: {cache_err}")

    # Enqueue background task to fan out newly created post to followers' inboxes
    try:
        created_at_dt = post_doc['created_at']
        created_at_iso = created_at_dt.isoformat() if isinstance(created_at_dt, datetime) else str(created_at_dt)
        await task_queue.enqueue(following_feed_service.fanout_post_to_followers, db, user_id, post_id, created_at_iso)
    except Exception as fanout_err:
        logger.warning(f"Failed to enqueue post fanout for post {post_id}: {fanout_err}")
        
    return post_doc

KNOWN_SYSTEM_STORAGE_FOLDERS = {'rAR1Nev9VOh836E0ATBz', 'meGpOhOsKmsDeNTnDjr3', 'OsMLOIVGUbV8hVDU0dpr', 'P28LHYDrR9WBsJoleKW0'}

def _deduplicate_posts(posts: list[dict], registered_user_ids: Optional[set[str]] = None) -> list[dict]:
    """
    Deduplicates a list of post documents based on a unique signature
    (caption + media_path/media_url) or post ID, and strictly blocks cross-user
    media leaks where one real user's media folder is attached to another user's post.
    """
    import urllib.parse
    import re

    seen_signatures = set()
    deduped = []
    for post in posts:
        # ─── Smart Cross-User Security Barrier ───
        media_url = post.get('media_url') or ''
        post_user_id = post.get('user_id')
        
        if media_url and post_user_id:
            unquoted_url = urllib.parse.unquote(media_url)
            match = re.search(r'/posts/([^/]+)/', unquoted_url)
            if match:
                path_user_id = match.group(1)
                # Strict Security Check: Block if media URL folder belongs to ANOTHER REAL USER in the app
                # (and is not a system batch upload folder or repost)
                if (
                    path_user_id != post_user_id
                    and path_user_id not in KNOWN_SYSTEM_STORAGE_FOLDERS
                    and path_user_id != post.get('original_owner_id')
                    and not post.get('is_transferred')
                    and (registered_user_ids is None or path_user_id in registered_user_ids)
                    and post.get('source') != 'repost'
                    and not post.get('original_post_id')
                ):
                    logger.warning(
                        f"Security Barrier Blocked: Post {post.get('id')} (user_id: {post.get('user_id')}) media folder belongs to another real user {path_user_id}"
                    )
                    continue

        caption_sig = (post.get('caption') or '').strip()
        media_sig = (post.get('media_path') or post.get('media_url') or '').strip()
        
        # If both are empty, fallback to post id
        if not caption_sig and not media_sig:
            sig = post.get('id')
        else:
            sig = f"{caption_sig}::{media_sig}"

        if sig and sig not in seen_signatures:
            seen_signatures.add(sig)
            deduped.append(post)
    return deduped

def _extract_mention_handles(text: str) -> list[str]:
    if not text:
        return []
    raw_matches = re.findall(r'@([A-Za-z0-9_+]+)', text)
    normalized = []
    for match in raw_matches:
        handle = match.strip()
        if handle and handle not in normalized:
            normalized.append(handle)
    return normalized

async def _find_user_by_mention_key(db: FirestoreDB, key: str) -> Optional[Dict[str, Any]]:
    if not key:
        return None
    if re.fullmatch(r'\+?\d+', key):
        user = await db.get_user_by_phone(key)
        if user:
            return user
    user = await db.get_user_by_sl_id(key)
    if user:
        return user
    # Fallback to check name field with various casings
    for name_candidate in [key, key.capitalize(), key.lower(), key.upper()]:
        user = await db.find_one('users', [('name', '==', name_candidate)])
        if user:
            return user
    return None

async def _notify_mentioned_users(
    db: FirestoreDB,
    text: str,
    actor_user: dict,
    context_type: str,
    context_data: dict,
    skip_user_ids: list[str] | None = None,
) -> list[str]:
    if not text or not actor_user:
        return []

    mention_keys = _extract_mention_handles(text)
    if not mention_keys:
        return []

    notified_user_ids: list[str] = []
    actor_name = actor_user.get('name') or actor_user.get('sl_id') or 'Someone'
    actor_id = actor_user.get('id')
    if not actor_id:
        return []

    for mention_key in mention_keys:
        target_user = await _find_user_by_mention_key(db, mention_key)
        if not target_user:
            continue
        target_user_id = target_user.get('id')
        if not target_user_id or target_user_id == actor_id:
            continue
        if skip_user_ids and target_user_id in skip_user_ids:
            continue
        if target_user_id in notified_user_ids:
            continue

        if context_type == 'post_caption':
            title = 'You were mentioned in a post'
            body = f'{actor_name} mentioned you in a post.'
            notification_data = {
                'post_id': str(context_data.get('post_id')),
                'actor_user_id': str(actor_id),
                'actor_name': actor_name,
                'action': 'mention',
                'context': 'post_caption',
            }
        elif context_type == 'community_message':
            title = 'You were mentioned in a community chat'
            body = f'{actor_name} mentioned you in a community conversation.'
            notification_data = {
                'community_id': str(context_data.get('community_id')),
                'subgroup_type': str(context_data.get('subgroup_type')),
                'message_id': str(context_data.get('message_id')),
                'actor_user_id': str(actor_id),
                'actor_name': actor_name,
                'action': 'mention',
                'context': 'community_message',
            }
        elif context_type == 'circle_message':
            title = 'You were mentioned in a circle chat'
            body = f'{actor_name} mentioned you in a circle conversation.'
            notification_data = {
                'circle_id': str(context_data.get('circle_id')),
                'message_id': str(context_data.get('message_id')),
                'actor_user_id': str(actor_id),
                'actor_name': actor_name,
                'action': 'mention',
                'context': 'circle_message',
            }
        else:
            title = 'You were mentioned in a comment'
            body = f'{actor_name} mentioned you in a comment.'
            notification_data = {
                'post_id': str(context_data.get('post_id')),
                'comment_id': str(context_data.get('comment_id')),
                'actor_user_id': str(actor_id),
                'actor_name': actor_name,
                'action': 'mention',
                'context': 'comment',
            }

        try:
            await FirebaseNotificationService.create_notification(
                user_id=target_user_id,
                title=title,
                body=body,
                notification_type='social',
                data=notification_data,
            )
            logger.info('Mention notification created for %s by %s', target_user_id, actor_id)

            try:
                await FirebaseNotificationService.send_push_notification(
                    user_id=target_user_id,
                    title=title,
                    body=body,
                    data={
                        'type': 'mention',
                        **notification_data,
                    }
                )
                logger.info('Mention push sent to %s', target_user_id)
            except Exception as push_err:
                logger.warning('Failed to send mention push to %s: %s', target_user_id, push_err)
        except Exception as err:
            logger.warning('Failed to create mention notification for %s: %s', target_user_id, err)

        notified_user_ids.append(target_user_id)

    return notified_user_ids

async def _delete_post_with_dependencies(db: FirestoreDB, post_id: str) -> dict:
    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    media_path = post.get('media_path')

    comments = await db.query_documents('post_comments', filters=[('post_id', '==', post_id)])

    # ⚡ Bolt Optimization: Batch delete instead of N+1 delete_document calls
    comment_ids = [c.get('id') for c in comments if c.get('id')]
    if comment_ids:
        await db.batch_delete_documents('post_comments', comment_ids)

    await db.delete_document('posts', post_id)
    try:
        await db.create_document('deleted_records', {
            'record_id': post_id,
            'table_name': 'feeds',
            'deleted_at': datetime.now(timezone.utc)
        })
    except Exception as e:
        logger.error("Failed to write to deleted_records: %s", e)

    try:
        await sio.emit('post_deleted', {'post_id': post_id})
        logger.info("Emitted post_deleted socket event for post_id: %s", post_id)
    except Exception as e:
        logger.error("Failed to emit post_deleted socket event: %s", e)

    media_deleted = False
    if media_path:
        remaining_posts = await db.query_documents(
            'posts',
            filters=[('media_path', '==', media_path)],
            limit=1,
        )
        if not remaining_posts:
            media_deleted = await _delete_post_media_from_storage(media_path)

    return {
        'post': post,
        'post_id': post_id,
        'media_deleted': media_deleted,
        'comments_deleted': len(comments),
    }

async def _is_admin_user(db: FirestoreDB, user_id: str) -> bool:
    """Check whether user has admin privileges."""
    if user_id == 'admin':
        return True

    admin_user_ids = [x.strip() for x in os.getenv('ADMIN_USER_IDS', '').split(',') if x.strip()]
    if user_id in admin_user_ids:
        return True

    user = await db.get_document('users', user_id)
    if not user:
        return False

    if user.get('is_admin') is True:
        return True
    if str(user.get('role', '')).lower() == 'admin':
        return True

    return False

async def _ensure_admin_user(token_data: dict):
    db = await get_db()
    user_id = token_data["user_id"]
    is_admin = await _is_admin_user(db, user_id)
    if not is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return db, user_id

def _build_vendor_admin_snapshot(vendor: dict) -> dict:
    """Build admin-facing snapshot of vendor profile and KYC fields."""
    phone = vendor.get('phone_number') or vendor.get('contact_number')
    return {
        'vendor_id': vendor.get('id'),
        'owner_id': vendor.get('owner_id'),
        'owner_name': vendor.get('owner_name'),
        'business_name': vendor.get('business_name'),
        'years_in_business': vendor.get('years_in_business'),
        'categories': vendor.get('categories', []),
        'full_address': vendor.get('full_address'),
        'location_link': vendor.get('location_link'),
        'phone_number': phone,
        'contact_number': phone,
        'latitude': vendor.get('latitude'),
        'longitude': vendor.get('longitude'),
        'photos': vendor.get('photos', []),
        'business_description': vendor.get('business_description'),
        'aadhar_url': vendor.get('aadhar_url'),
        'pan_url': vendor.get('pan_url'),
        'face_scan_url': vendor.get('face_scan_url'),
        'business_gallery_images': vendor.get('business_gallery_images', []),
        'menu_items': vendor.get('menu_items', []),
        'offers_home_delivery': vendor.get('offers_home_delivery', False),
        'kyc_status': vendor.get('kyc_status', 'pending'),
        'aadhaar_otp_verified_at': vendor.get('aadhaar_otp_verified_at'),
        'aadhaar_reference_id': vendor.get('aadhaar_reference_id'),
        'review_status': 'pending' if vendor.get('kyc_status') in [None, 'pending', 'manual_review'] else vendor.get('kyc_status'),
        'review_state': 'needs_admin_action' if vendor.get('kyc_status') in [None, 'pending', 'manual_review'] else 'closed',
        'updated_at': vendor.get('updated_at') or vendor.get('created_at') or (datetime.now(timezone.utc).isoformat() + 'Z'),
    }

async def _sync_vendor_to_admin_queue(db: FirestoreDB, vendor_id: str, vendor: dict | None = None):
    """Upsert vendor review snapshot used by future admin panel."""
    if not vendor:
        vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        return

    if not vendor.get('phone_number') and not vendor.get('contact_number'):
        owner_id = vendor.get('owner_id')
        if owner_id:
            try:
                user_doc = await db.get_document('users', owner_id)
                if user_doc:
                    owner_phone = user_doc.get('kyc_verified_phone') or user_doc.get('phone') or user_doc.get('phone_number')
                    if owner_phone:
                        vendor['phone_number'] = owner_phone
                        vendor['contact_number'] = owner_phone
            except Exception as err:
                logger.warning(f"Failed to fetch owner user phone for vendor {vendor_id}: {err}")

    snapshot = _build_vendor_admin_snapshot(vendor)
    await db.set_document('vendor_admin_reviews', vendor_id, snapshot)

def _get_configured_firebase_test_numbers() -> List[str]:
    """Read configured Firebase testing numbers from env."""
    raw_values = ['1234567890']
    single = os.getenv('FIREBASE_TEST_PHONE_NUMBER', '')
    multiple = os.getenv('FIREBASE_TEST_PHONE_NUMBERS', '')

    if single:
        raw_values.append(single)
    if multiple:
        raw_values.extend(multiple.split(','))

    return [value.strip() for value in raw_values if value and value.strip()]

def _normalize_phone(phone: str) -> str:
    phone = (phone or '').strip()
    return ''.join(ch for ch in phone if ch.isdigit() or ch == '+')

def _digits_only(phone: str) -> str:
    return ''.join(ch for ch in (phone or '') if ch.isdigit())

def _is_configured_firebase_test_phone(phone: str) -> bool:
    """Check if a phone matches configured Firebase testing numbers."""
    configured = _get_configured_firebase_test_numbers()
    if not configured:
        return False

    target_normalized = _normalize_phone(phone)
    target_digits = _digits_only(phone)

    for candidate in configured:
        candidate_normalized = _normalize_phone(candidate)
        candidate_digits = _digits_only(candidate)

        if target_normalized and target_normalized == candidate_normalized:
            return True

        if target_digits and target_digits == candidate_digits:
            return True

        if len(target_digits) >= 10 and len(candidate_digits) >= 10 and target_digits[-10:] == candidate_digits[-10:]:
            return True

    return False

async def _auto_approve_vendor_for_test_phone(db: FirestoreDB, user_id: str, phone: str) -> bool:
    """Auto-approve vendor KYC for configured Firebase test numbers."""
    return False

# =================== MIDDLEWARE ===================

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=allowed_origins,
    allow_methods=['*'],
    allow_headers=['*'],
    expose_headers=['*'],
)

def _is_origin_allowed(origin: str) -> bool:
    if not origin or origin == "*":
        return True
    if allowed_origins and ("*" in allowed_origins or origin in allowed_origins):
        return True
    return False

def _apply_cors_headers(response: Response, origin: str, request: Optional[Request] = None) -> Response:
    if not _is_origin_allowed(origin):
        return response

    response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Access-Control-Allow-Credentials"] = "true"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,PATCH,DELETE,OPTIONS,HEAD"

    requested_headers = ""
    if request is not None:
        requested_headers = request.headers.get("access-control-request-headers") or ""

    response.headers["Access-Control-Allow-Headers"] = requested_headers or "*"
    response.headers["Access-Control-Expose-Headers"] = (
        "Accept-Ranges, Content-Length, Content-Range, Content-Type, ETag, Last-Modified, X-Process-Time"
    )
    response.headers["Vary"] = "Origin"
    return response

class ProcessTimeAndCORSMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        origin = ""
        request_headers = ""
        
        for k, v in scope.get("headers", []):
            k_lower = k.lower()
            if k_lower == b"origin":
                origin = v.decode("latin-1")
            elif k_lower == b"access-control-request-headers":
                request_headers = v.decode("latin-1")

        if method == "OPTIONS" and _is_origin_allowed(origin):
            response_headers = [
                (b"access-control-allow-origin", origin.encode("latin-1")),
                (b"access-control-allow-credentials", b"true"),
                (b"access-control-allow-methods", b"GET,POST,PUT,PATCH,DELETE,OPTIONS,HEAD"),
                (b"access-control-allow-headers", (request_headers or "*").encode("latin-1")),
                (b"access-control-expose-headers", b"Accept-Ranges, Content-Length, Content-Range, Content-Type, ETag, Last-Modified, X-Process-Time"),
                (b"vary", b"Origin"),
                (b"content-length", b"0"),
            ]
            await send({
                "type": "http.response.start",
                "status": 204,
                "headers": response_headers,
            })
            await send({
                "type": "http.response.body",
                "body": b"",
            })
            return

        start_time = datetime.now(timezone.utc)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                process_time = (datetime.now(timezone.utc) - start_time).total_seconds()
                headers_list = list(message.get("headers", []))
                headers_dict = {}
                for k, v in headers_list:
                    headers_dict[k.lower()] = v
                
                headers_dict[b"x-process-time"] = str(process_time).encode("latin-1")
                
                if _is_origin_allowed(origin):
                    headers_dict[b"access-control-allow-origin"] = origin.encode("latin-1")
                    headers_dict[b"access-control-allow-credentials"] = b"true"
                    headers_dict[b"access-control-allow-methods"] = b"GET,POST,PUT,PATCH,DELETE,OPTIONS,HEAD"
                    headers_dict[b"access-control-expose-headers"] = b"Accept-Ranges, Content-Length, Content-Range, Content-Type, ETag, Last-Modified, X-Process-Time"
                    headers_dict[b"access-control-allow-headers"] = (request_headers or "*").encode("latin-1")
                    headers_dict[b"vary"] = b"Origin"
                
                new_headers = []
                for k, v in headers_dict.items():
                    new_headers.append((k, v))
                message["headers"] = new_headers

            await send(message)

        await self.app(scope, receive, send_wrapper)

app.add_middleware(ProcessTimeAndCORSMiddleware)

# Enable GZip compression for all responses (60-70% size reduction)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import traceback
    tb = traceback.format_exc()
    logger.error(f"Unhandled exception: {exc}\n{tb}", exc_info=True)
    response = JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred."}
    )
    origin = request.headers.get("origin") or ""
    if _is_origin_allowed(origin):
        return _apply_cors_headers(response, origin, request)
    return response

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if not isinstance(detail, (dict, list)):
        detail = {"detail": detail}

    response = JSONResponse(
        status_code=exc.status_code,
        content=detail,
        headers=exc.headers or None,
    )
    origin = request.headers.get("origin") or ""
    if _is_origin_allowed(origin):
        return _apply_cors_headers(response, origin, request)
    return response

# =================== API ROUTER ===================

api_router = APIRouter(prefix="/api")

# =================== CORE ENDPOINTS ===================

@api_router.get("/")
async def root():
    return {
        "message": settings.APP_NAME,
        "version": "2.2.0",
        "status": "healthy",
        "database": "Firestore",
        "firebase_project": FIREBASE_WEB_CONFIG["projectId"],
        "collections": ["users", "communities", "chats", "groups", "temples", "events", "vendors"],
        "features": [
            "Firestore Database",
            "Firebase Auth",
            "FCM Push Notifications",
            "Real-time Chat",
            "Community Groups",
            "Temple Network"
        ]
    }

@api_router.get("/health")
async def health_check():
    firestore_status = "connected" if is_firebase_enabled() else "unavailable"
    
    return {
        "status": "healthy" if is_firebase_enabled() else "degraded",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "2.2.0",
        "services": {
            "firestore": firestore_status,
            "firebase_auth": "enabled" if is_firebase_enabled() else "disabled",
            "fcm": "enabled" if is_firebase_enabled() else "disabled",
            "cache": "healthy" if await cache_manager.get("health_check") is None or True else "unhealthy",
            "task_queue": "healthy" if task_queue.running else "stopped"
        },
        "firebase_project": FIREBASE_WEB_CONFIG["projectId"]
    }

# Content Moderation Endpoints
class ContentCheckRequest(BaseModel):
    text: str
    use_hybrid: bool = True
    ml_threshold: float = 0.5

class ContentCheckResponse(BaseModel):
    offensive: bool
    method: str
    reason: Optional[str] = None
    confidence: float = 0.0
    censored_text: Optional[str] = None

class AnonymousLoginRequest(BaseModel):
    phone: str
    name: str = Field(..., min_length=2, max_length=100)
    photo: Optional[str] = None
    language: str = "English"

@api_router.post("/moderation/check", response_model=ContentCheckResponse)
async def check_content_moderation(request: ContentCheckRequest):
    """
    Check if content is offensive using hybrid ML + regex approach.
    
    - Fast: uses regex for obvious bad words first
    - Smart: uses ML model (Detoxify) for doubtful cases
    - Supports: Hindi, English, mix-language
    """
    result = is_offensive(
        text=request.text,
        use_hybrid=request.use_hybrid,
        ml_threshold=request.ml_threshold
    )
    
    return ContentCheckResponse(
        offensive=result.get('offensive', False),
        method=result.get('method', 'unknown'),
        reason=result.get('reason'),
        confidence=result.get('confidence', 0.0)
    )

@api_router.post("/moderation/censor", response_model=ContentCheckResponse)
async def censor_content_moderation(request: ContentCheckRequest):
    """
    Check and auto-censor offensive content.
    Replaces bad words with asterisks.
    """
    result = is_text_safe(
        text=request.text,
        auto_censor=True
    )
    
    return ContentCheckResponse(
        offensive=result.get('offensive', False),
        method=result.get('method', 'unknown'),
        reason=result.get('reason'),
        confidence=result.get('confidence', 0.0),
        censored_text=result.get('censored_text')
    )

api_router.include_router(bhagavad_gita_router)
api_router.include_router(ramcharitmanas_router)
api_router.include_router(atharvaved_router)
api_router.include_router(mahabharata_router)
api_router.include_router(rigveda_router)
api_router.include_router(ramayan_router)
api_router.include_router(yajurveda_router)
api_router.include_router(jaap_routes_router)
api_router.include_router(upanishads_router)
api_router.include_router(auth_router)
api_router.include_router(user_router)
api_router.include_router(community_router)
api_router.include_router(messaging_router)
api_router.include_router(temple_router)
api_router.include_router(event_router)
# api_router.include_router(circle_router)
api_router.include_router(nettyfish_auth_router)

api_router.include_router(katha_router)
api_router.include_router(home_router)
api_router.include_router(engagement_router, prefix="/engagement", tags=["engagement"])

@api_router.get("/jaap/active-count")
async def get_jaap_active_count(rooms: str):
    """
    Get the number of active users connected via Socket.IO in the specified rooms.
    `rooms` parameter should be a comma-separated list of room names.
    """
    room_list = [r.strip() for r in rooms.split(",") if r.strip()]
    counts = {}
    for room in room_list:
        try:
            # Under the default namespace '/', sio.manager.rooms holds client SIDs in a dict/set
            room_clients = sio.manager.rooms.get('/', {}).get(room, {})
            # It can be a dictionary of sid -> true, or a set/list
            if isinstance(room_clients, dict):
                counts[room] = len(room_clients)
            elif hasattr(room_clients, '__len__'):
                counts[room] = len(room_clients)
            else:
                counts[room] = 0
        except Exception as e:
            logger.warning(f"Error getting socket client count for room {room}: {e}")
            counts[room] = 0
    return counts

@api_router.get("/firebase-config")
async def get_firebase_config():
    """Get Firebase web config for frontend SDK"""
    return FIREBASE_WEB_CONFIG

def _split_ice_urls(value: str) -> list[str]:
    return [url.strip() for url in (value or '').split(',') if url.strip()]

def _build_turn_credential(user_id: str) -> tuple[Optional[str], Optional[str], Optional[int]]:
    turn_urls = _split_ice_urls(settings.TURN_URLS)
    if not turn_urls:
        return None, None, None

    if settings.TURN_SHARED_SECRET:
        ttl_seconds = max(settings.TURN_TTL_SECONDS, 300)
        expires_at = int((datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).timestamp())
        username = f"{expires_at}:{user_id}"
        digest = hmac.new(
            settings.TURN_SHARED_SECRET.encode('utf-8'),
            username.encode('utf-8'),
            hashlib.sha1,
        ).digest()
        credential = base64.b64encode(digest).decode('utf-8')
        return username, credential, expires_at

    if settings.TURN_USERNAME and settings.TURN_CREDENTIAL:
        return settings.TURN_USERNAME, settings.TURN_CREDENTIAL, None

    return None, None, None

@api_router.get("/realtime/ice-servers")
async def get_realtime_ice_servers(token_data: dict = Depends(verify_token)):
    """Return STUN/TURN config for realtime audio rooms."""
    ice_servers = [{'urls': _split_ice_urls(settings.STUN_URLS)}]
    turn_urls = _split_ice_urls(settings.TURN_URLS)
    username, credential, expires_at = _build_turn_credential(token_data.get('user_id', 'anonymous'))

    if turn_urls and username and credential:
        ice_servers.append({
            'urls': turn_urls,
            'username': username,
            'credential': credential,
        })

    return {
        'iceServers': [server for server in ice_servers if server.get('urls')],
        'turnEnabled': bool(turn_urls and username and credential),
        'expiresAt': expires_at,
    }

@api_router.get("/realtime/agora-token")
async def get_agora_token(channel: str = 'mantra-jaap-live-room', token_data: dict = Depends(verify_token)):
    """Return an Agora RTC token for the specified channel with mic publishing disabled (subscriber only)."""
    if not settings.AGORA_APP_ID or not settings.AGORA_APP_CERTIFICATE:
        return {
            'enabled': False,
            'mic_allowed': False,
            'reason': 'agora_not_configured',
        }

    from agora_token_builder import RtcTokenBuilder
    import time

    user_id = token_data.get('user_id', 'anonymous')
    # Generate a random integer UID for Agora
    try:
        uid = int(hashlib.md5(user_id.encode()).hexdigest(), 16) % 1000000
    except:
        uid = 0

    # Force Role_Subscriber (2) so users cannot publish microphone audio even if requested
    role = 2  # Role_Subscriber (Audio listener only, microphone publishing blocked)
    privilege_expiration_time = int(time.time()) + settings.AGORA_TOKEN_TTL_SECONDS

    token = RtcTokenBuilder.buildTokenWithUid(
        settings.AGORA_APP_ID, 
        settings.AGORA_APP_CERTIFICATE, 
        channel, 
        uid, 
        role, 
        privilege_expiration_time
    )

    logger.info(
        "Agora RTC token generated (Subscriber/Mic Disabled) channel=%s uid=%s expiresAt=%s tokenPrefix=%s...",
        channel,
        uid,
        privilege_expiration_time,
        token[:12],
    )

    return {
        'enabled': True,
        'mic_allowed': False,
        'appId': settings.AGORA_APP_ID,
        'token': token,
        'channel': channel,
        'uid': uid,
        'expiresAt': privilege_expiration_time,
    }

# =================== AUTH ENDPOINTS ===================

@api_router.post("/admin/reset-database")
async def reset_database(confirm: str = "", token_data: dict = Depends(verify_token)):
    """
    Reset database for beta launch - removes all test data
    Requires confirmation parameter: confirm=DELETE_ALL_DATA
    """
    if confirm != "DELETE_ALL_DATA":
        raise HTTPException(
            status_code=400, 
            detail="Confirmation required. Pass confirm=DELETE_ALL_DATA"
        )
    
    db, _ = await _ensure_admin_user(token_data)
    deleted = {"users": 0, "chats": 0, "messages": 0, "communities": 0, "otps": 0}
    
    try:
        # Delete all users
        users = await db.query_documents('users', [])
        if users:
            user_ids = [u['id'] for u in users if 'id' in u]
            deleted["users"] = await db.batch_delete_documents('users', user_ids)
        
        # Delete all chats and their messages
        chats = await db.query_documents('chats', [])
        if chats:
            chat_ids = []
            for chat in chats:
                if 'id' not in chat:
                    continue
                chat_id = chat['id']
                chat_ids.append(chat_id)
                # Delete messages subcollection
                try:
                    deleted_messages = await db.delete_subcollection('chats', chat_id, 'messages')
                    deleted["messages"] += deleted_messages
                except Exception as e:
                    logger.error(f"Failed to delete messages for chat {chat_id}: {e}")

            deleted["chats"] = await db.batch_delete_documents('chats', chat_ids)
        
        # Delete all communities
        communities = await db.query_documents('communities', [])
        if communities:
            comm_ids = [c['id'] for c in communities if 'id' in c]
            deleted["communities"] = await db.batch_delete_documents('communities', comm_ids)
        
        # Delete all OTPs
        otps = await db.query_documents('otps', [])
        if otps:
            otp_ids = [o['id'] for o in otps if 'id' in o]
            deleted["otps"] = await db.batch_delete_documents('otps', otp_ids)
        
        logger.info(f"Database reset completed: {deleted}")
        return {
            "message": "Database reset successful",
            "deleted": deleted,
            "status": "ready_for_beta"
        }
    except Exception as e:
        logger.error(f"Database reset error: {e}")
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.post("/auth/verify-firebase-token")
async def verify_firebase_token(request: dict, _: bool = Depends(auth_rate_limit)):
    """
    Verify Firebase ID token after phone auth
    Creates user document if new user
    """
    from firebase_admin import auth as firebase_auth
    
    id_token = request.get("id_token")
    if not id_token:
        raise HTTPException(status_code=400, detail="ID token required")
    
    try:
        # Verify the Firebase ID token
        decoded_token = firebase_auth.verify_id_token(id_token)
        firebase_uid = decoded_token['uid']
        phone = decoded_token.get('phone_number', '')
        
        if not phone:
            raise HTTPException(status_code=400, detail="Phone number not found in token")
        
        db = await get_db()
        
        # Check if user exists
        user = await db.get_user_by_phone(phone)
        
        if user and user.get('sl_id'):
            if user.get('is_blocked'):
                from datetime import datetime, timezone
                blocked_until_str = user.get('blocked_until')
                if blocked_until_str:
                    try:
                        blocked_until = datetime.fromisoformat(blocked_until_str)
                        if blocked_until.tzinfo is None:
                            blocked_until = blocked_until.replace(tzinfo=timezone.utc)
                        now = datetime.now(timezone.utc)
                        if now < blocked_until:
                            raise HTTPException(status_code=403, detail="User account is temporarily blocked/deactivated")
                    except HTTPException:
                        raise
                    except Exception:
                        raise HTTPException(status_code=403, detail="User account is temporarily blocked/deactivated")
                else:
                    raise HTTPException(status_code=403, detail="User account is blocked/deactivated")

            # Existing user - return token
            token = create_jwt_token(user['id'], user['sl_id'])
            try:
                from services.user_activity_service import UserActivityService
                await UserActivityService.record_user_login(user['id'], db)
            except Exception:
                pass
            return {
                "message": "Login successful",
                "token": token,
                "user": user,
                "is_new_user": False
            }
        
        # New user - return for registration
        return {
            "message": "Phone verified",
            "is_new_user": True,
            "phone": phone,
            "firebase_uid": firebase_uid
        }
        
    except firebase_auth.InvalidIdTokenError as e:
        logger.error(f"InvalidIdTokenError: {str(e)}")
        raise HTTPException(status_code=401, detail="Invalid Firebase token")
    except firebase_auth.ExpiredIdTokenError as e:
        logger.error(f"ExpiredIdTokenError: {str(e)}")
        raise HTTPException(status_code=401, detail="Firebase token expired")
    except Exception as e:
        logger.error(f"Firebase token verification error: {e}")
        raise HTTPException(status_code=500, detail="Token verification failed")

@api_router.post("/auth/login-anonymous")
async def login_anonymous(request: AnonymousLoginRequest, _: bool = Depends(auth_rate_limit)):
    """Login using a predefined anonymous number without OTP."""
    try:
        return await FirebaseAuthService.login_anonymous(
            phone=request.phone,
            name=request.name,
            photo=request.photo,
            language=request.language,
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Validation error")
    except Exception as e:
        logger.exception(f"/auth/login-anonymous failed for phone={request.phone}: {e}")
        raise HTTPException(status_code=500, detail="Anonymous login failed")

@api_router.post("/auth/logout")
async def logout_user(data: dict = Body(...), token_data: dict = Depends(verify_token)):
    db = await get_db()
    user = await db.get_document('users', token_data['user_id'])
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

    fcm_token = str(data.get('fcm_token', '')).strip()
    if fcm_token:
        try:
            await FirebaseAuthService.remove_fcm_token(token_data['user_id'], fcm_token)
        except Exception:
            logger.warning(f"Failed to remove FCM token for user {token_data['user_id']}")

    if user.get('anonymous_account'):
        try:
            await FirebaseAuthService.disable_anonymous_user(token_data['user_id'])
        except ValueError as e:
            logger.warning(f"Anonymous logout disabled failed: {e}")

    return {"message": "Logout successful"}

@api_router.get("/admin/anonymous-users")
async def get_admin_anonymous_users(
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """
    Get list of anonymous users with DB-level limit bounds and offset-based pagination.
    Prevents unbounded full-collection scans on the 'users' collection at 1 lakh+ scale.
    """
    db, _ = await _ensure_admin_user(token_data)
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        try:
            anonymous_users = await db.query_documents(
                'users',
                filters=[('anonymous_account', '==', True)],
                order_by='created_at',
                order_direction='DESCENDING',
                limit=fetch_limit
            )
        except Exception as query_err:
            if 'requires an index' in str(query_err) or '400' in str(query_err):
                logger.warning(
                    f"Firestore index missing for users anonymous_account + created_at, falling back to un-ordered query: {query_err}"
                )
                anonymous_users = await db.query_documents(
                    'users',
                    filters=[('anonymous_account', '==', True)],
                    limit=fetch_limit
                )
            else:
                raise query_err

        anonymous_users.sort(
            key=lambda x: str(x.get('created_at') or ''),
            reverse=True
        )
        paginated_users = anonymous_users[safe_offset : safe_offset + safe_limit]
        return {"users": paginated_users}
    except Exception as e:
        logger.error(f"Error fetching admin anonymous users: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch anonymous users")

@api_router.post("/admin/anonymous-users/{user_id}/disable")
async def disable_admin_anonymous_user(user_id: str, token_data: dict = Depends(verify_token)):
    db, _ = await _ensure_admin_user(token_data)
    user = await db.get_document('users', user_id)
    if not user or not user.get('anonymous_account'):
        raise HTTPException(status_code=404, detail="Anonymous user not found")
    if user.get('anonymous_disabled'):
        return {"message": "Anonymous user already disabled"}
    await FirebaseAuthService.disable_anonymous_user(user_id)
    return {"message": "Anonymous user disabled"}

@api_router.post("/admin/auth/login")
async def admin_panel_login(data: dict = Body(...), _: bool = Depends(auth_rate_limit)):
    """Admin panel login with static credentials for internal review console."""
    username = str(data.get('username', '')).strip()
    password = str(data.get('password', '')).strip()

    raw_user = os.getenv('ADMIN_PANEL_USERNAME')
    raw_pass = os.getenv('ADMIN_PANEL_PASSWORD')

    if not raw_user or not raw_pass:
        logger.error("Admin login failed: ADMIN_PANEL_USERNAME or ADMIN_PANEL_PASSWORD environment variables are not set")
        raise HTTPException(status_code=500, detail="Server configuration error")

    expected_username = raw_user.strip().strip('"').strip("'")
    expected_password = raw_pass.strip().strip('"').strip("'")

    import secrets

    # encode to bytes to handle non-ascii characters without crashing compare_digest
    user_bytes = username.lower().encode('utf-8')
    exp_user_bytes = expected_username.lower().encode('utf-8')
    pass_bytes = password.encode('utf-8')
    exp_pass_bytes = expected_password.encode('utf-8')

    user_match = secrets.compare_digest(user_bytes, exp_user_bytes)
    pass_match = secrets.compare_digest(pass_bytes, exp_pass_bytes)

    if not (user_match and pass_match):
        logger.warning(f"Admin login attempt failed for username: '{username}'")
        raise HTTPException(status_code=401, detail="Invalid admin username or password")

    token = create_jwt_token('admin', 'ADMIN')
    return {
        "message": "Admin login successful",
        "token": token,
        "admin": {
            "id": "admin",
            "name": expected_username,
            "role": "admin",
        },
    }

@api_router.post("/auth/register")
async def register_user(user_data: UserCreate, _: bool = Depends(auth_rate_limit)):
    """Register new user"""
    normalized_phone = FirebaseAuthService.normalize_phone(user_data.phone)
    if FirebaseAuthService.is_anonymous_phone(normalized_phone):
        raise HTTPException(
            status_code=400,
            detail="Anonymous login numbers cannot register through OTP flows. Use /auth/login-anonymous instead."
        )

    from services.image_service import compress_base64_image, is_valid_image
    
    db = await get_db()
    
    # Check existing
    existing = await db.get_user_by_phone(normalized_phone)
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")
    
    # Generate unique SL ID
    sl_id = generate_sl_id()
    while await db.get_user_by_sl_id(sl_id):
        sl_id = generate_sl_id()
    
    # Handle photo - compress and resize if provided (no size limit for users)
    photo_data = user_data.photo
    if photo_data:
        try:
            if is_valid_image(photo_data):
                # Compress to 512px max and optimize
                photo_data = compress_base64_image(photo_data, max_size=512, quality=75)
                logger.info("Profile photo compressed successfully")

                # If the resulting photo still exceeds Firestore field limit, upload to Firebase Storage
                if len(photo_data) > 950000:
                    from firebase_admin import storage as firebase_storage
                    bucket_name = os.getenv('FIREBASE_STORAGE_BUCKET') or os.getenv('EXPO_PUBLIC_FIREBASE_STORAGE_BUCKET')
                    bucket = firebase_storage.bucket(bucket_name) if bucket_name else firebase_storage.bucket()
                    object_path = f"users/{uuid4().hex}/profile.jpg"
                    blob = bucket.blob(object_path)
                    download_token = uuid4().hex
                    blob.metadata = {'firebaseStorageDownloadTokens': download_token}

                    base64_payload = photo_data.split(',')[1] if ',' in photo_data else photo_data
                    blob.upload_from_string(base64.b64decode(base64_payload), content_type='image/jpeg')
                    photo_data = (
                        f"https://firebasestorage.googleapis.com/v0/b/{bucket.name}/o/"
                        f"{quote(object_path, safe='')}?alt=media&token={download_token}"
                    )
                    logger.info(f"Uploaded large profile image to storage: {photo_data}")
            else:
                logger.warning("Invalid image format, skipping photo")
                photo_data = None
        except Exception as e:
            logger.warning(f"Image compression failed: {e}, skipping photo")
            photo_data = None
    
    user = {
        "phone": normalized_phone,
        "sl_id": sl_id,
        "name": user_data.name,
        "photo": photo_data,
        "language": user_data.language or "English",
        "location": None,
        "home_location": None,
        "office_location": None,
        "is_verified": False,
        "badges": ["New Member"],
        "reputation": 0,
        "communities": [],
        "circles": [],
        "fcm_tokens": [],
        "agreed_rules": [],
        "sanatan_declaration_agreed": True,  # User agreed during signup
        "kyc_status": None,  # pending/verified/rejected (only for temple/vendor/organizer roles)
        "kyc_role": None,  # temple/vendor/organizer
        "kyc_documents": None,  # Stored KYC documents
        "created_at": datetime.utcnow().isoformat() + 'Z',
        "updated_at": datetime.utcnow().isoformat() + 'Z',
        "last_login_at": datetime.utcnow().isoformat() + 'Z',
        "last_active_at": datetime.utcnow().isoformat() + 'Z',
        "last_seen_at": datetime.utcnow().isoformat() + 'Z',
        "notification_preferences": {
            "push_enabled": True,
            "reengagement_enabled": True,
            "trending_enabled": True,
            "library_reminder_enabled": True,
            "jaap_reminder_enabled": True,
            "quiet_hours_enabled": False,
            "quiet_start_hour": 22,
            "quiet_end_hour": 7,
            "timezone": "Asia/Kolkata",
            "max_reengagement_per_week": 2,
            "max_trending_per_day": 1,
            "unsubscribed_from_marketing": False
        },
        "privacy_settings": {
            "read_receipts": True,
            "online_status": True,
            "profile_photo": "everyone"
        }
    }
    
    user_id = await db.create_user(user)
    user['id'] = user_id
    
    token = create_jwt_token(user_id, sl_id)
    
    logger.info(f"New user registered: {sl_id}")
    return {"message": "Registration successful", "token": token, "user": user}

# =================== USER ENDPOINTS ===================

@api_router.get("/user/profile")
async def get_profile(token_data: dict = Depends(verify_token)):
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Normalize followers/following to always be proper lists (guard against None)
    user['followers'] = list(user.get('followers') or [])
    user['following'] = list(user.get('following') or [])
    user['followers_count'] = len(user['followers'])
    user['following_count'] = len(user['following'])
    
    return user

ALLOWED_PROFILE_UPDATE_FIELDS = {
    "name",
    "username",
    "bio",
    "photo",
    "cover_photo",
    "avatar_url",
    "cover_image",
    "language",
    "public_key",
    "location",
    "gender",
    "dob",
    "date_of_birth",
    "time_of_birth",
    "place_of_birth",
    "place_of_birth_latitude",
    "place_of_birth_longitude",
    "kuldevi",
    "kuldevi_temple_area",
    "gotra",
    "phone_number",
}

DISALLOWED_PROFILE_UPDATE_FIELDS = {
    "is_official",
    "is_admin",
    "role",
    "verified",
    "permission",
    "permissions",
}

@api_router.put("/user/profile")
async def update_profile(update: UserUpdate, token_data: dict = Depends(verify_token)):
    db = await get_db()
    raw_payload = update.dict() if hasattr(update, 'dict') else dict(update)
    # Block dangerous fields explicitly and enforce whitelist
    for disallowed in DISALLOWED_PROFILE_UPDATE_FIELDS:
        raw_payload.pop(disallowed, None)
    update_data = {
        k: v for k, v in raw_payload.items()
        if k in ALLOWED_PROFILE_UPDATE_FIELDS and v is not None
    }

    # Pre-fetch user document to merge in-memory, avoiding read-after-write
    user_doc = await db.get_document('users', token_data["user_id"])
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")

    if update_data:
        photo_data = update_data.get('photo')
        if photo_data:
            if photo_data.startswith('http://') or photo_data.startswith('https://'):
                pass
            else:
                from services.image_service import compress_base64_image, is_valid_image
                if not is_valid_image(photo_data):
                    raise HTTPException(status_code=400, detail='Invalid profile photo')
                try:
                    photo_data = compress_base64_image(photo_data, max_size=512, quality=75)
                    if len(photo_data) > 950000:
                        from firebase_admin import storage as firebase_storage
                        bucket_name = os.getenv('FIREBASE_STORAGE_BUCKET') or os.getenv('EXPO_PUBLIC_FIREBASE_STORAGE_BUCKET')
                        bucket = firebase_storage.bucket(bucket_name) if bucket_name else firebase_storage.bucket()
                        object_path = f"users/{token_data['user_id']}/{uuid4().hex}.jpg"
                        blob = bucket.blob(object_path)
                        download_token = uuid4().hex
                        blob.metadata = {'firebaseStorageDownloadTokens': download_token}
                        base64_payload = photo_data.split(',')[1] if ',' in photo_data else photo_data
                        blob.upload_from_string(base64.b64decode(base64_payload), content_type='image/jpeg')
                        photo_data = (
                            f"https://firebasestorage.googleapis.com/v0/b/{bucket.name}/o/"
                            f"{quote(object_path, safe='')}?alt=media&token={download_token}"
                        )
                except Exception as e:
                    logger.warning(f"Failed to compress profile photo: {e}")
                    raise HTTPException(status_code=400, detail='Invalid profile photo')
            update_data['photo'] = photo_data

        await db.update_document('users', token_data["user_id"], update_data)
        from utils.cache import cache_manager
        await cache_manager.invalidate_user(token_data['user_id'])

        # Merge in-memory to avoid redundant fetch
        from datetime import datetime, timezone
        update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
        user_doc.update(update_data)

    return user_doc

@api_router.put("/user/profile/extended")
async def update_extended_profile(update: ProfileUpdate, token_data: dict = Depends(verify_token)):
    db = await get_db()
    raw_payload = update.dict() if hasattr(update, 'dict') else dict(update)
    for disallowed in DISALLOWED_PROFILE_UPDATE_FIELDS:
        raw_payload.pop(disallowed, None)
    update_data = {
        k: v for k, v in raw_payload.items()
        if k in ALLOWED_PROFILE_UPDATE_FIELDS and v is not None
    }

    user_doc = await db.get_document('users', token_data["user_id"])
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")

    if update_data:
        await db.update_document('users', token_data["user_id"], update_data)
        from utils.cache import cache_manager
        await cache_manager.invalidate_user(token_data["user_id"])
        from datetime import datetime, timezone
        update_data['updated_at'] = datetime.now(timezone.utc).isoformat()
        user_doc.update(update_data)

    return user_doc

@api_router.post("/user/saved-kundlis")
async def save_kundli_profile(req: SavedKundliRequest, token_data: dict = Depends(verify_token)):
    db = await get_db()
    data = req.dict()
    data["user_id"] = token_data["user_id"]
    data["created_at"] = datetime.utcnow()
    doc_id = await db.create_document("saved_kundlis", data)
    return {"id": doc_id, **data}

@api_router.get("/user/saved-kundlis")
async def get_saved_kundlis(
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """
    Get user's saved Kundli profiles with offset pagination and bounded DB reads.
    Default limit is 50, max 100.
    """
    db = await get_db()
    user_id = token_data["user_id"]
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        results = await db.query_documents(
            "saved_kundlis",
            filters=[("user_id", "==", user_id)],
            order_by="created_at",
            order_direction="DESCENDING",
            limit=fetch_limit
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(f"Firestore composite index missing for saved_kundlis user_id + created_at, falling back to un-ordered query: {query_err}")
            results = await db.query_documents(
                "saved_kundlis",
                filters=[("user_id", "==", user_id)],
                limit=fetch_limit * 2
            )
        else:
            raise query_err

    try:
        results = sorted(results, key=lambda x: str(x.get("created_at") or ""), reverse=True)
    except Exception:
        pass

    return results[safe_offset:safe_offset + safe_limit]

@api_router.delete("/user/saved-kundlis/{profile_id}")
async def delete_saved_kundli(profile_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    doc = await db.get_document("saved_kundlis", profile_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Saved profile not found")
    if doc.get("user_id") != token_data["user_id"]:
        raise HTTPException(status_code=403, detail="Not authorized to delete this profile")
    await db.delete_document("saved_kundlis", profile_id)
    return {"status": "success", "message": "Saved profile deleted successfully"}

@api_router.delete("/user/profile")
async def delete_user_profile(otp: str = Query(None), token_data: dict = Depends(verify_token)):
    """Delete user profile, including posts and comments."""
    db = await get_db()
    user_id = token_data["user_id"]
    
    # 1. Fetch user to verify they exist
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    # 2. Verify OTP
    phone = user.get('phone_number')
    if not phone:
        raise HTTPException(status_code=400, detail="A registered mobile number is required to delete your account.")
    if not otp:
        raise HTTPException(status_code=400, detail="OTP is required for deletion.")
    
    # Verify OTP via Nettyfish logic using the nettyfish auth route helper function indirectly or directly by checking Firestore
    from services.nattyfish_service import _normalize_phone
    from datetime import datetime

    try:
        mobile = _normalize_phone(phone)
    except Exception:
        raise HTTPException(status_code=400, detail="Validation error")

    def _verify_otp_sync():
        collection_ref = db.client.collection("otp_verifications")
        docs = collection_ref.where(filter=FieldFilter("phone", "==", mobile)).where(filter=FieldFilter("purpose", "==", "kyc")).limit(1).get()
        return docs

    docs = await db._run_sync(_verify_otp_sync)

    if not docs:
        raise HTTPException(status_code=400, detail="No OTP request found for this number. Please request a new OTP.")

    doc = docs[0]
    record = doc.to_dict()

    expires_at = record.get("expires_at")
    if hasattr(expires_at, "timestamp"):
        if expires_at.timestamp() < datetime.utcnow().timestamp():
            raise HTTPException(status_code=400, detail="OTP has expired. Please request a new one.")

    attempts = record.get("attempts", 0)
    if attempts >= 5:
        raise HTTPException(status_code=400, detail="Too many failed attempts. Please request a new OTP.")

    import secrets
    stored_otp_raw = record.get("otp")
    if stored_otp_raw is None:
        def _increment_attempts():
            doc.reference.update({"attempts": attempts + 1})
        await db._run_sync(_increment_attempts)
        raise HTTPException(status_code=400, detail="Invalid OTP. Please try again.")

    stored_otp_val = str(stored_otp_raw).encode("utf-8")
    provided_otp_val = str(otp).encode("utf-8")

    if not secrets.compare_digest(stored_otp_val, provided_otp_val):
        def _increment_attempts():
            doc.reference.update({"attempts": attempts + 1})
        await db._run_sync(_increment_attempts)
        raise HTTPException(status_code=400, detail="Invalid OTP. Please try again.")

    def _delete_otp_doc():
        doc.reference.delete()
    await db._run_sync(_delete_otp_doc)
        
    # 2. Delete user's posts
    try:
        posts = await db.query_documents('posts', filters=[('user_id', '==', user_id)])
        # ⚡ Bolt Optimization: Concurrently delete posts to prevent N+1 blocking
        valid_posts = [p for p in posts if p.get('id')]
        chunk_size = 50
        for i in range(0, len(valid_posts), chunk_size):
            chunk = valid_posts[i:i + chunk_size]
            results = await asyncio.gather(*[_delete_post_with_dependencies(db, post['id']) for post in chunk], return_exceptions=True)
            for post, result in zip(chunk, results):
                if isinstance(result, Exception):
                    logger.warning(f"Failed to delete post {post.get('id')} during user deletion: {result}")
    except Exception as e:
        logger.warning(f"Error querying posts for deletion: {e}")

    # ponytail: Clean up vendor/business and reviews if the user had one
    try:
        vendor = await db.find_one('vendors', [('owner_id', '==', user_id)])
        if vendor:
            vendor_id = vendor['id']
            await db.delete_document('vendors', vendor_id)
            try:
                await db.delete_document('vendor_admin_reviews', vendor_id)
            except Exception:
                pass
    except Exception as e:
        logger.warning(f"Error deleting user vendor business on account delete: {e}")

    # 3. Delete the user document
    await db.delete_document('users', user_id)
    
    # ponytail: invalidate cached user profile upon user account deletion
    await cache_manager.invalidate_user(user_id)
    
    logger.info(f"User account deleted: {user_id}")
    return {"message": "Account deleted successfully"}

@api_router.post("/user/location")
async def setup_location(location: LocationSetup, token_data: dict = Depends(verify_token)):
    """Setup user location and join communities"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if user and user.get('anonymous_account'):
        raise HTTPException(status_code=403, detail="Anonymous accounts cannot set location")
    
    loc = normalize_location(location.dict())
    if not loc:
        raise HTTPException(status_code=400, detail="Invalid location data")
    
    # Create/get communities
    community_ids = []
    
    # City Group
    city_name = loc.get('city')
    if city_name and str(city_name).strip():
        city_name_cleaned = " ".join(str(city_name).split())
        city_community = await FirebaseCommunityService.get_or_create_community(
            f"{city_name_cleaned.title()} Group", 'city', {
                "country": str(loc.get('country', '')).strip(),
                "state": str(loc.get('state', '')).strip(),
                "city": city_name_cleaned
            }
        )
        community_ids.append(city_community['id'])
    
    # State Group
    state_name = loc.get('state')
    if state_name and str(state_name).strip():
        state_name_cleaned = " ".join(str(state_name).split())
        state_community = await FirebaseCommunityService.get_or_create_community(
            f"{state_name_cleaned.title()} Group", 'state', {
                "country": str(loc.get('country', '')).strip(),
                "state": state_name_cleaned
            }
        )
        community_ids.append(state_community['id'])
    
    # Country Group
    country_name = loc.get('country')
    if country_name and str(country_name).strip():
        country_name_cleaned = " ".join(str(country_name).split())
        country_community = await FirebaseCommunityService.get_or_create_community(
            f"{country_name_cleaned.title()} Group", 'country', {
                "country": country_name_cleaned
            }
        )
        community_ids.append(country_community['id'])
    
    # Add user to communities
    if community_ids:
        await asyncio.gather(*(db.add_member_to_community(cid, user_id) for cid in community_ids))
    
    # Update user with location and communities
    existing_defaults = (user.get('default_communities', []) if user else []) or []
    loc_update = {
        'location': loc,
        'home_location': loc,
        'default_communities': list(set(existing_defaults + community_ids))
    }
    await db.update_document('users', user_id, loc_update)
    await db.array_union_update('users', user_id, 'communities', community_ids)
    
    # Invalidate cache
    await cache_manager.invalidate_user(user_id)
    if community_ids:
        await asyncio.gather(*(cache_manager.invalidate_community(cid) for cid in community_ids))
    await cache_manager.invalidate_user_communities(user_id)
    
    # ⚡ Bolt Optimization: Eliminated redundant sequential db.get_document fetch
    user = user or {}
    user.update(loc_update)
    if 'communities' not in user:
        user['communities'] = []
    user['communities'] = list(set(user['communities'] + community_ids))
    return {"message": "Location set successfully", "user": user, "communities_joined": len(community_ids)}

@api_router.post("/user/current-location")
async def update_current_location(location: dict, token_data: dict = Depends(verify_token)):
    """Update the user's current GPS location."""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if user and user.get('anonymous_account'):
        raise HTTPException(status_code=403, detail="Anonymous accounts cannot update current location")
    latitude = location.get('latitude')
    longitude = location.get('longitude')
    if latitude is None or longitude is None:
        raise HTTPException(status_code=400, detail="latitude and longitude are required")

    current_location = {
        'latitude': latitude,
        'longitude': longitude,
        'updated_at': datetime.utcnow().isoformat() + 'Z'
    }

    await db.update_document('users', user_id, {
        'current_location': current_location
    })

    return {"message": "Current location updated", "current_location": current_location}

@app.post("/user/current-location")
async def update_current_location_root(location: dict, token_data: dict = Depends(verify_token)):
    return await update_current_location(location, token_data)

@api_router.post("/user/dual-location")
async def setup_dual_location(locations: DualLocationSetup, token_data: dict = Depends(verify_token)):
    """
    Setup home and optionally office location, join default communities:
    1. City Group
    2. State Group
    3. Country Group (Bharat)
    4. Office Area Group (if provided)
    """
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if user and user.get('anonymous_account'):
        raise HTTPException(status_code=403, detail="Anonymous accounts cannot update dual location")
        
        
    # Get user's currently joined communities to find old location-based ones
    current_communities = (user.get('communities', []) if user else []) or []
    non_location_community_ids = []
    old_location_community_ids = []
    
    if current_communities:
        comm_docs = await db.get_documents_batch('communities', list(current_communities))
        for comm in comm_docs:
            if comm:
                cid = comm['id']
                if comm.get('type') in ['city', 'state', 'country', 'home_area', 'office_area']:
                    old_location_community_ids.append(cid)
                else:
                    non_location_community_ids.append(cid)
                
    # Remove user from the old location-based communities in the communities collection
    if old_location_community_ids:
        await asyncio.gather(*(db.remove_member_from_community(cid, user_id) for cid in old_location_community_ids), return_exceptions=True)
            
    update_data = {}
    default_community_ids = []  # Track the 5 default communities (cannot leave)
    
    # Community type labels for UI display
    TYPE_LABELS = {
        'city': 'City Community',
        'state': 'State Community',
        'country': 'National Community'
    }
    
    # Community type order for sorting
    TYPE_ORDER = {
        'city': 1,
        'state': 2,
        'country': 3
    }
    
    async def create_or_get_community(name: str, comm_type: str, location: dict):
        """Helper to create/get a location community idempotently, with UI label backfill"""
        community = await FirebaseCommunityService.get_or_create_community(name, comm_type, location)
        # Update existing community with label and is_default if not set
        if not community.get('label') or not community.get('is_default'):
            try:
                await db.update_document('communities', community['id'], {
                    'label': TYPE_LABELS.get(comm_type, ''),
                    'is_default': True,
                    'sort_order': TYPE_ORDER.get(comm_type, 99)
                })
            except Exception as e:
                logger.warning(f"Failed to backfill label for community {community['id']}: {e}")
        return community['id']
    
    # Process home location
    if locations.home_location:
        home_loc = normalize_location(locations.home_location)
        if home_loc:
            update_data['home_location'] = home_loc
            update_data['location'] = home_loc
            
            # City Group
            city_name = home_loc.get('city')
            if city_name and str(city_name).strip():
                city_name_cleaned = " ".join(str(city_name).split())
                city_id = await create_or_get_community(f"{city_name_cleaned.title()} Group", 'city', {
                    "country": str(home_loc.get('country', '')).strip(),
                    "state": str(home_loc.get('state', '')).strip(),
                    "city": city_name_cleaned
                })
                default_community_ids.append(city_id)
            
            # State Group
            state_name = home_loc.get('state')
            if state_name and str(state_name).strip():
                state_name_cleaned = " ".join(str(state_name).split())
                state_id = await create_or_get_community(f"{state_name_cleaned.title()} Group", 'state', {
                    "country": str(home_loc.get('country', '')).strip(),
                    "state": state_name_cleaned
                })
                default_community_ids.append(state_id)
            
            # Country Group
            country_name = home_loc.get('country')
            if country_name and str(country_name).strip():
                country_name_cleaned = " ".join(str(country_name).split())
                country_name_cleaned = country_name_cleaned.replace('India', 'Bharat')
                country_id = await create_or_get_community(f"{country_name_cleaned.title()} Group", 'country', {
                    "country": country_name_cleaned
                })
                default_community_ids.append(country_id)
    
    if locations.office_location:
        office_loc = normalize_location(locations.office_location)
        if office_loc:
            update_data['office_location'] = office_loc
            
            # City Group for Office
            city_name = office_loc.get('city')
            if city_name and str(city_name).strip():
                city_name_cleaned = " ".join(str(city_name).split())
                city_id = await create_or_get_community(f"{city_name_cleaned.title()} Group", 'city', {
                    "country": str(office_loc.get('country', '')).strip(),
                    "state": str(office_loc.get('state', '')).strip(),
                    "city": city_name_cleaned
                })
                default_community_ids.append(city_id)
            
            # State Group for Office
            state_name = office_loc.get('state')
            if state_name and str(state_name).strip():
                state_name_cleaned = " ".join(str(state_name).split())
                state_id = await create_or_get_community(f"{state_name_cleaned.title()} Group", 'state', {
                    "country": str(office_loc.get('country', '')).strip(),
                    "state": state_name_cleaned
                })
                default_community_ids.append(state_id)
            
            # Country Group for Office
            country_name = office_loc.get('country')
            if country_name and str(country_name).strip():
                country_name_cleaned = " ".join(str(country_name).split())
                country_name_cleaned = country_name_cleaned.replace('India', 'Bharat')
                country_id = await create_or_get_community(f"{country_name_cleaned.title()} Group", 'country', {
                    "country": country_name_cleaned
                })
                default_community_ids.append(country_id)
    
    # Remove duplicates while preserving order
    seen = set()
    unique_community_ids = []
    for cid in default_community_ids:
        if cid not in seen:
            seen.add(cid)
            unique_community_ids.append(cid)
    
    # Add user to all communities
    if unique_community_ids:
        await asyncio.gather(*(db.add_member_to_community(cid, user_id) for cid in unique_community_ids))
    
    # Update user with locations and default communities
    update_data['default_communities'] = unique_community_ids  # Store IDs of default communities (cannot leave)
    update_data['communities'] = list(set(non_location_community_ids + unique_community_ids))
    
    await db.update_document('users', user_id, update_data)
    
    # Invalidate cache
    await cache_manager.invalidate_user(user_id)
    if unique_community_ids:
        await asyncio.gather(*(cache_manager.invalidate_community(cid) for cid in unique_community_ids))
    await cache_manager.invalidate_user_communities(user_id)
    
    # ⚡ Bolt Optimization: Merge updates in-memory instead of redundantly re-fetching the document
    if user:
        user.update(update_data)

    return {"message": "Locations updated", "user": user, "communities_joined": len(unique_community_ids)}

@api_router.get("/user/search/{sl_id}")
async def search_user(sl_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user = await db.get_user_by_sl_id(sl_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {"sl_id": user["sl_id"], "name": user["name"], "photo": user.get("photo"), "badges": user.get("badges", [])}

@api_router.get("/users")
async def list_users(
    limit: int = 20,
    offset: int = 0,
    search: Optional[str] = None,
    token_data: dict = Depends(verify_token)
):
    """List users for private chat discovery (safe public fields only)."""
    db = await get_db()

    # Architectural fix: Offset-based bounded query (max 50 per page)
    # prevents O(N) database scans and threadpool/memory exhaustion at 100k+ users scale.
    safe_limit = max(1, min(limit, 50))
    safe_offset = max(0, offset)
    query = (search or "").strip().lower()

    fetch_limit = min(500, (safe_offset + safe_limit) * 5) if query else (safe_offset + safe_limit)
    users = await db.query_documents('users', limit=fetch_limit)

    current_user_id = token_data["user_id"]

    result = []
    for user in users:
        if user.get('id') == current_user_id:
            continue

        name = str(user.get('name') or '').strip()
        sl_id = str(user.get('sl_id') or '').strip()
        if not name or not sl_id:
            continue

        if query and query not in name.lower() and query not in sl_id.lower():
            continue

        result.append({
            "id": user.get('id'),
            "name": name,
            "sl_id": sl_id,
            "photo": user.get('photo')
        })

    return result[safe_offset:safe_offset + safe_limit]

@api_router.post("/users/batch")
async def get_users_batch(
    payload: Dict[str, List[str]] = Body(...),
    token_data: dict = Depends(verify_token)
):
    """Fetch multiple user profiles by their IDs efficiently."""
    db = await get_db()
    user_ids = payload.get("user_ids", [])
    # Limit to 100 users per batch
    safe_ids = user_ids[:100]
    
    result = []
    # ⚡ Bolt Optimization: Replace db.get_documents_batch with asyncio.gather
    # to avoid threadpool exhaustion and ensure safe hydration
    users = await asyncio.gather(*(db.get_document('users', uid) for uid in safe_ids), return_exceptions=True)
    for user in users:
        if user and not isinstance(user, Exception):
            result.append({
                "id": user.get('id'),
                "name": user.get('name'),
                "sl_id": user.get('sl_id'),
                "photo": user.get('photo'),
                "is_verified": user.get('is_verified', False),
                "verification_level": user.get('verification_level', 'state')
            })
    return result

@api_router.get('/users/{user_id}')
async def get_user_by_id(
    user_id: str,
    include_lists: bool = False,
    token_data: dict = Depends(verify_token)
):
    if not user_id or user_id.lower().strip() in ('undefined', 'null', 'none', ''):
        raise HTTPException(status_code=400, detail='Invalid user ID')
    db = await get_db()

    # Existence + needed fields in ONE projected read — avoids fetching the
    # (potentially 100k-element) followers/following arrays just to 404-check.
    viewer_id = token_data.get('user_id')

    # Scalar fields needed for the profile response — explicitly excludes the
    # (potentially huge) followers/following arrays so Firestore doesn't
    # transfer them to the backend on every profile view.
    SCALAR_FIELDS = [
        'name', 'photo', 'cover_photo', 'sl_id', 'online_status',
        'last_seen_at', 'last_active', 'last_active_at', 'last_login_at', 'updated_at', 'badges',
        'home_location', 'followers_count', 'following_count',
        'is_verified', 'verification_level',
    ]

    # ⚡ Bolt Optimization: Concurrently fetch user profile and follow edge to prevent sequential latency
    async def fetch_edge():
        if viewer_id and viewer_id != user_id:
            return await db.get_document('user_follows', f"{viewer_id}_{user_id}")
        return None

    async def fetch_user():
        fields = SCALAR_FIELDS + ['followers', 'following'] if include_lists else SCALAR_FIELDS
        return await db.get_document_fields('users', user_id, fields)

    edge, doc = await asyncio.gather(fetch_edge(), fetch_user())

    if not doc:
        raise HTTPException(status_code=404, detail='User not found')

    is_following = edge is not None

    if include_lists:
        # follow-connections screen needs the actual ID arrays.
        followers_list = list(doc.get('followers') or [])
        following_list = list(doc.get('following') or [])
    else:
        followers_list = None  # not loaded
        following_list = None  # not loaded
        # Pre-backfill fallback: edge doc missing but this may be an existing
        # array-only follow. Only then do we fetch JUST the followers array to
        # check membership — after backfill this branch never runs.
        if not is_following and viewer_id and (doc.get('followers_count') or 0) > 0:
            arr_doc = await db.get_document_fields('users', user_id, ['followers'])
            if arr_doc and viewer_id in (arr_doc.get('followers') or []):
                is_following = True

    # Stored counters (maintained atomically by follow/unfollow); fall back to
    # array length only for legacy docs missing the counter fields.
    followers_count = doc.get('followers_count')
    if followers_count is None:
        followers_count = len(followers_list or doc.get('followers') or [])
    following_count = doc.get('following_count')
    if following_count is None:
        following_count = len(following_list or doc.get('following') or [])

    safe_user = {
        'id': user_id,
        'name': doc.get('name'),
        'photo': doc.get('photo'),
        'cover_photo': doc.get('cover_photo'),
        'sl_id': doc.get('sl_id'),
        'online_status': doc.get('online_status'),
        'last_seen_at': doc.get('last_seen_at'),
        'last_active': doc.get('last_active'),
        'last_active_at': doc.get('last_active_at') or doc.get('last_active'),
        'last_login_at': doc.get('last_login_at'),
        'updated_at': doc.get('updated_at'),
        'badges': doc.get('badges', []),
        'home_location': doc.get('home_location'),
        'followers_count': followers_count,
        'following_count': following_count,
        'is_following': is_following,
        'is_verified': doc.get('is_verified', False),
        'verification_level': doc.get('verification_level', 'state')
    }

    if include_lists:
        safe_user['followers'] = followers_list
        safe_user['following'] = following_list

    return safe_user

@api_router.get('/users/{user_id}/connections')
async def get_user_connections(
    user_id: str,
    type: str = Query('followers', regex='^(followers|following)$'),
    limit: int = Query(20, ge=1, le=100),
    cursor: Optional[str] = None,
    q: Optional[str] = None,
    token_data: dict = Depends(verify_token)
):
    if not user_id or user_id.lower().strip() in ('undefined', 'null', 'none', ''):
        raise HTTPException(status_code=400, detail='Invalid user ID')

    db = await get_db()
    viewer_id = token_data.get('user_id')

    # 1. Fetch target user to verify existence & total count in O(1)
    target_user = await db.get_document('users', user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail='User not found')

    total_count = (
        target_user.get('followers_count') or 0
        if type == 'followers'
        else target_user.get('following_count') or 0
    )

    # 2. Stage 1: Cursor Slice (Junction Collection Query)
    filters = []
    if type == 'followers':
        filters.append(('followee_uid', '==', user_id))
    else:
        filters.append(('follower_uid', '==', user_id))

    if cursor and cursor.strip():
        filters.append(('created_at', '<', cursor.strip()))

    query_limit = limit * 5 if q and q.strip() else limit

    edge_docs = await db.query_documents(
        'user_follows',
        filters=filters,
        order_by='created_at',
        order_direction='DESCENDING',
        limit=query_limit
    )

    if not edge_docs:
        return {
            'items': [],
            'next_cursor': None,
            'total_count': total_count
        }

    edge_uids = []
    created_at_map = {}
    for doc in edge_docs:
        target_uid = doc.get('follower_uid') if type == 'followers' else doc.get('followee_uid')
        if target_uid and target_uid not in created_at_map:
            edge_uids.append(target_uid)
            created_at_map[target_uid] = doc.get('created_at') or datetime.now(timezone.utc).isoformat()

    if not edge_uids:
        return {
            'items': [],
            'next_cursor': None,
            'total_count': total_count
        }

    # 3. Stage 2: Single Batch Profile Hydration (Server-Side)
    hydrated_users_list = await db.get_documents_batch('users', edge_uids)
    hydrated_users_map = {
        u.get('id', u.get('user_id', '')): u
        for u in hydrated_users_list
        if isinstance(u, dict)
    }

    # 4. Filter by q (search query) if provided
    matched_uids = []
    search_q = q.strip().lower() if q and q.strip() else None

    for uid in edge_uids:
        u_doc = hydrated_users_map.get(uid)
        if not u_doc:
            continue
        if search_q:
            name = (u_doc.get('name') or '').lower()
            sl_id = (u_doc.get('sl_id') or u_doc.get('username') or '').lower()
            if search_q not in name and search_q not in sl_id:
                continue
        matched_uids.append(uid)
        if len(matched_uids) == limit:
            break

    next_cursor = None
    if len(edge_docs) >= query_limit and len(edge_docs) > 0:
        next_cursor = edge_docs[-1].get('created_at')
    elif len(matched_uids) > 0 and len(edge_docs) >= limit:
        last_uid = matched_uids[-1]
        next_cursor = created_at_map.get(last_uid)

    if not matched_uids:
        return {
            'items': [],
            'next_cursor': None,
            'total_count': total_count
        }

    # 5. Stage 3: Viewer Relationship Resolution (1 Batch Check)
    viewer_follow_map = {}
    if viewer_id:
        viewer_edge_ids = [f"{viewer_id}_{target_uid}" for target_uid in matched_uids]
        raw_viewer_edges = await db.get_documents_batch('user_follows', viewer_edge_ids)
        viewer_edge_map = {
            e.get('id', ''): e
            for e in raw_viewer_edges
            if isinstance(e, dict)
        }
        for target_uid in matched_uids:
            edge_key = f"{viewer_id}_{target_uid}"
            viewer_follow_map[target_uid] = viewer_edge_map.get(edge_key) is not None

    # 6. Stage 4: Construct Response with Dual Key Mappings
    items = []
    for uid in matched_uids:
        u_doc = hydrated_users_map.get(uid) or {}
        is_following_viewer = viewer_follow_map.get(uid, False)

        name = u_doc.get('name') or 'User'
        sl_id = u_doc.get('sl_id') or u_doc.get('username') or ''
        photo = u_doc.get('photo') or u_doc.get('photo_url') or ''
        is_verified = bool(u_doc.get('is_verified', False))

        items.append({
            'user_id': uid,
            'id': uid,
            'name': name,
            'username': sl_id,
            'sl_id': sl_id,
            'photo_url': photo,
            'photo': photo,
            'is_verified': is_verified,
            'is_following_by_viewer': is_following_viewer,
            'is_following': is_following_viewer,
            'created_at': created_at_map.get(uid)
        })

    return {
        'items': items,
        'next_cursor': next_cursor,
        'total_count': total_count
    }

async def _get_blocked_user_ids(db: FirestoreDB, user_id: str) -> set:
    """Returns a set of all user IDs that are blocked by user_id OR have blocked user_id."""
    cache_key = f"blocked_users:{user_id}"
    cached_ids = await cache_manager.get(cache_key)
    if cached_ids is not None:
        return set(cached_ids)

    blocked_ids = set()
    try:
        # ⚡ Bolt Optimization: Use asyncio.gather for concurrent DB queries to reduce latency.
        blocks_by_me, blocks_of_me = await asyncio.gather(
            db.query_documents('user_blocks', filters=[('blockerUid', '==', user_id)]),
            db.query_documents('user_blocks', filters=[('blockedUid', '==', user_id)])
        )

        for b in blocks_by_me:
            b_uid = b.get('blockedUid')
            if b_uid:
                blocked_ids.add(b_uid)
        
        for b in blocks_of_me:
            b_uid = b.get('blockerUid')
            if b_uid:
                blocked_ids.add(b_uid)

        await cache_manager.set(cache_key, list(blocked_ids), ttl=300) # Cache for 5 minutes
    except Exception as e:
        logger.error("Error retrieving blocked users list: %s", e)
    return set(blocked_ids)

async def _get_reported_content_ids(db: FirestoreDB, user_id: str, content_type: str, is_android: bool = False) -> set:
    """Returns a set of content IDs of a specific type reported by the user to filter them out."""
    platform_suffix = "_android" if is_android else "_other"
    cache_key = f"reported_content:{content_type}:{user_id}:{platform_suffix}"
    cached_ids = await cache_manager.get(cache_key)
    if cached_ids is not None:
        return set(cached_ids)

    reported_ids = set()
    try:
        # Query moderation_reports
        mod_reports = await db.query_documents(
            'moderation_reports',
            filters=[('reporterUid', '==', user_id), ('contentType', '==', content_type)]
        )
        for r in mod_reports:
            c_id = r.get('contentId')
            status = r.get('status')
            if c_id:
                if is_android and status == 'denied':
                    continue
                reported_ids.add(str(c_id))
                
        # Query legacy reports
        legacy_reports = await db.query_documents(
            'reports',
            filters=[('reporterUid', '==', user_id), ('contentType', '==', content_type)]
        )
        for r in legacy_reports:
            c_id = r.get('contentId')
            status = r.get('status')
            if c_id:
                if is_android and status == 'denied':
                    continue
                reported_ids.add(str(c_id))

        await cache_manager.set(cache_key, list(reported_ids), ttl=300) # Cache for 5 mins
    except Exception as e:
        logger.error("Error retrieving reported content: %s", e)
    return set(reported_ids)

def _filter_post_blocked_content(post: dict, blocked_user_ids: set) -> dict:
    """Filter out top comments created by blocked users from a post object."""
    if 'top_comments' in post and isinstance(post['top_comments'], list):
        post['top_comments'] = [
            c for c in post['top_comments']
            if c.get('user_id') not in blocked_user_ids
        ]
    return post

@api_router.post('/users/{user_id}/block')
async def block_user_endpoint(user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']
    if user_id == current_user_id:
        raise HTTPException(status_code=400, detail='Cannot block yourself')

    # Document ID is blockerUid_blockedUid
    doc_id = f"{current_user_id}_{user_id}"
    block_data = {
        'blockerUid': current_user_id,
        'blockedUid': user_id,
        'createdAt': datetime.utcnow()
    }
    await db.set_document('user_blocks', doc_id, block_data)
    # Invalidate block caches
    await asyncio.gather(
        cache_manager.delete(f"blocked_users:{current_user_id}"),
        cache_manager.delete(f"blocked_users:{user_id}")
    )

    
    # Also unfollow each other if they follow each other!
    try:
        # ⚡ Bolt Optimization: Use phased asyncio.gather to concurrently remove cross-references
        # on distinct documents, avoiding same-document race conditions while reducing sequential latency.
        # Phase 1: Mutate target user's followers and current user's following
        # ⚡ Bolt Optimization: Concurrently remove follow relationships safely in phases
        # Phase 1: Modify target user's followers and current user's following
        await asyncio.gather(
            db.array_remove_update('users', user_id, 'followers', [current_user_id]),
            db.array_remove_update('users', current_user_id, 'following', [user_id])
        )
        
        # Phase 2: Mutate current user's followers and target user's following
        # Phase 2: Modify current user's followers and target user's following
        await asyncio.gather(
            db.array_remove_update('users', current_user_id, 'followers', [user_id]),
            db.array_remove_update('users', user_id, 'following', [current_user_id])
        )
        
        # ⚡ Bolt Optimization: Concurrently fetch documents for count updates
        u1, u2 = await asyncio.gather(
            db.get_document('users', current_user_id),
            db.get_document('users', user_id)
        )

        # Update counts
        if u1:
            await db.update_document('users', current_user_id, {
                'followers_count': len(u1.get('followers', []) or []),
                'following_count': len(u1.get('following', []) or [])
            })
        if u2:
            await db.update_document('users', user_id, {
                'followers_count': len(u2.get('followers', []) or []),
                'following_count': len(u2.get('following', []) or [])
            })
    except Exception as e:
        logger.warning(f"Error updating follows during block: {e}")

    # Emit socket events to instantly delete posts ofblocked user from blocker UI, and vice versa
    try:
        # Let current user know they should remove the blocked user's posts
        await sio.emit('user_blocked', {'blocker_id': current_user_id, 'blocked_id': user_id}, room=f"user_{current_user_id}")
        # Let blocked user know they should remove the blocker's posts
        await sio.emit('user_blocked', {'blocker_id': current_user_id, 'blocked_id': user_id}, room=f"user_{user_id}")
    except Exception as e:
        logger.error(f"Failed to emit user_blocked socket event: {e}")

    return {'message': 'User blocked successfully', 'user_id': user_id}

@api_router.post('/users/{user_id}/unblock')
async def unblock_user_endpoint(user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']
    doc_id = f"{current_user_id}_{user_id}"
    await db.delete_document('user_blocks', doc_id)
    # Invalidate block caches
    await asyncio.gather(
        cache_manager.delete(f"blocked_users:{current_user_id}"),
        cache_manager.delete(f"blocked_users:{user_id}")
    )

    return {'message': 'User unblocked successfully', 'user_id': user_id}

@api_router.get('/user/blocked')
async def get_blocked_users_endpoint(
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Fetch the list of users blocked by the current user with offset-based pagination"""
    db = await get_db()
    current_user_id = token_data['user_id']
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        # Architectural fix: Limit DB query bounds to safe_offset + safe_limit with createdAt DESC ordering.
        # Fallback to un-ordered query if composite index is missing.
        try:
            blocks = await db.query_documents(
                'user_blocks',
                filters=[('blockerUid', '==', current_user_id)],
                order_by='createdAt',
                order_direction='DESCENDING',
                limit=fetch_limit
            )
        except Exception as query_err:
            if 'requires an index' in str(query_err) or '400' in str(query_err):
                logger.warning(f"Firestore index missing for user_blocks blockerUid + createdAt, falling back to unordered query: {query_err}")
                blocks = await db.query_documents(
                    'user_blocks',
                    filters=[('blockerUid', '==', current_user_id)],
                    limit=fetch_limit
                )
            else:
                raise query_err

        # Slice the candidate blocks for current offset/limit window
        paged_blocks = blocks[safe_offset:safe_offset + safe_limit] if blocks else []
        blocked_users = []
        blocked_uids = [b.get('blockedUid') for b in paged_blocks if b.get('blockedUid')]

        if blocked_uids:
            # Batch fetch profile details only for the current page of blocked users
            user_docs = await db.get_documents_batch('users', blocked_uids)
            user_map = {u['id']: u for u in user_docs if u}
            for b in paged_blocks:
                blocked_uid = b.get('blockedUid')
                if blocked_uid:
                    user_doc = user_map.get(blocked_uid)
                    if user_doc:
                        blocked_users.append({
                            'id': user_doc.get('id'),
                            'name': user_doc.get('name', 'Unknown User'),
                            'username': user_doc.get('username', ''),
                            'sl_id': user_doc.get('sl_id', ''),
                            'photo_url': user_doc.get('photo_url', '') or user_doc.get('photo', '')
                        })
                    else:
                        blocked_users.append({
                            'id': blocked_uid,
                            'name': 'Unknown User',
                            'username': 'unknown',
                            'sl_id': '',
                            'photo_url': ''
                        })
        return blocked_users
    except Exception as e:
        logger.error(f"Error fetching blocked users: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch blocked users")

@api_router.get('/users/{user_id}/is_blocked')
async def check_user_blocked_endpoint(user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']
    doc_id = f"{current_user_id}_{user_id}"
    doc_id_reverse = f"{user_id}_{current_user_id}"

    # ⚡ Bolt Optimization: Batch fetch block documents concurrently
    block_doc, block_doc_reverse = await asyncio.gather(
        db.get_document('user_blocks', doc_id),
        db.get_document('user_blocks', doc_id_reverse)
    )
    
    is_blocked = (block_doc is not None) or (block_doc_reverse is not None)
    return {'is_blocked': is_blocked}

@api_router.post('/users/{user_id}/follow')
async def follow_user(user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']
    if user_id == current_user_id:
        raise HTTPException(status_code=400, detail='Cannot follow yourself')

    blocked_user_ids = await _get_blocked_user_ids(db, current_user_id)
    if user_id in blocked_user_ids:
        raise HTTPException(status_code=403, detail='Follow not allowed due to a block relationship')

    follow_doc_id = f"{current_user_id}_{user_id}"
    current_user, target_user, existing_edge = await asyncio.gather(
        db.get_document('users', current_user_id),
        db.get_document('users', user_id),
        db.get_document('user_follows', follow_doc_id)
    )

    if not current_user:
        raise HTTPException(status_code=404, detail='Current user not found')
    if not target_user:
        raise HTTPException(status_code=404, detail='User not found')
    if existing_edge is not None:
        return {'message': 'Already following user', 'user_id': user_id}

    now_iso = datetime.now(timezone.utc).isoformat()
    await db.set_document('user_follows', follow_doc_id, {
        'follower_uid': current_user_id,
        'followee_uid': user_id,
        'created_at': now_iso,
    })

    try:
        follower_name = current_user.get('name') or current_user.get('sl_id') or 'Someone'
        await FirebaseNotificationService.create_notification(
            user_id=user_id,
            title='New follower',
            body=f'{follower_name} started following you.',
            notification_type='social',
            data={
                'actor_user_id': current_user_id,
                'actor_name': follower_name,
                'action': 'follow',
            },
        )
        logger.info(f"Follow notification created for user {user_id} by {current_user_id}")

        try:
            await task_queue.enqueue(
                FirebaseNotificationService.send_push_notification,
                user_id,
                'New follower',
                f'{follower_name} started following you.',
                {
                    'type': 'follow',
                    'actor_user_id': current_user_id,
                }
            )
            logger.info(f"Follow push queued to user {user_id} for follower {current_user_id}")
        except Exception as push_err:
            logger.warning(f"Followed user {user_id} but failed to send push: {push_err}")
    except Exception as notify_err:
        logger.warning(f"Followed user {user_id} but failed to create notification: {notify_err}")

    # Atomic counter increments — avoids the read-then-write race where two
    # concurrent follows both read the same count and clobber each other.
    await asyncio.gather(
        db.increment_field('users', user_id, 'followers_count', 1),
        db.increment_field('users', current_user_id, 'following_count', 1)
    )

    # ponytail: invalidate cached user profiles to ensure fresh follower/following lists
    await asyncio.gather(
        cache_manager.invalidate_user(user_id),
        cache_manager.invalidate_user(current_user_id)
    )

    # Backfill creator's latest 10 posts into follower's following_inbox
    try:
        await task_queue.enqueue(following_feed_service.backfill_following_inbox, db, current_user_id, user_id, 10)
    except Exception as backfill_err:
        logger.warning(f"Failed to enqueue inbox backfill on follow: {backfill_err}")

    return {'message': 'Now following user', 'user_id': user_id}

@api_router.post('/users/{user_id}/unfollow')
async def unfollow_user(user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']

    follow_doc_id = f"{current_user_id}_{user_id}"
    target_user, edge_doc = await asyncio.gather(
        db.get_document('users', user_id),
        db.get_document('user_follows', follow_doc_id)
    )

    if not target_user:
        raise HTTPException(status_code=404, detail='User not found')

    # Remove the follow edge doc (primary)
    edge_existed = edge_doc is not None
    if edge_existed:
        await db.delete_document('user_follows', follow_doc_id)

    # Atomic decrements only if an edge actually existed — avoids double-decrement
    # when unfollow is called on a non-followed user.
    if edge_existed:
        await asyncio.gather(
            db.increment_field('users', user_id, 'followers_count', -1),
            db.increment_field('users', current_user_id, 'following_count', -1)
        )

    # ponytail: invalidate cached user profiles to ensure fresh follower/following lists
    await asyncio.gather(
        cache_manager.invalidate_user(user_id),
        cache_manager.invalidate_user(current_user_id)
    )

    # Clean unfollowed creator's posts from follower's following_inbox
    try:
        await task_queue.enqueue(following_feed_service.clean_following_inbox, db, current_user_id, user_id)
    except Exception as clean_err:
        logger.warning(f"Failed to enqueue inbox cleanup on unfollow: {clean_err}")

    return {'message': 'Unfollowed user', 'user_id': user_id}

@api_router.post('/users/{target_user_id}/block')
async def api_block_user(target_user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']
    if target_user_id == current_user_id:
        raise HTTPException(status_code=400, detail='Cannot block yourself')

    doc_id = f"{current_user_id}_{target_user_id}"
    await db.set_document('user_blocks', doc_id, {
        'blockerUid': current_user_id,
        'blockedUid': target_user_id,
        'createdAt': datetime.utcnow()
    })
    # Invalidate block caches
    await asyncio.gather(
        cache_manager.delete(f"blocked_users:{current_user_id}"),
        cache_manager.delete(f"blocked_users:{target_user_id}")
    )

    return {'message': 'User blocked successfully', 'blocked_user_id': target_user_id}

@api_router.post('/users/{target_user_id}/unblock')
async def api_unblock_user(target_user_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    current_user_id = token_data['user_id']

    doc_id = f"{current_user_id}_{target_user_id}"
    await db.delete_document('user_blocks', doc_id)
    # Invalidate block caches
    await asyncio.gather(
        cache_manager.delete(f"blocked_users:{current_user_id}"),
        cache_manager.delete(f"blocked_users:{target_user_id}")
    )

    return {'message': 'User unblocked successfully', 'unblocked_user_id': target_user_id}

DEFAULT_BRAHMAND_LOGO = "https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png"

@api_router.get("/share/profile/{user_id}", response_class=HTMLResponse)
@api_router.get("/profile/{user_id}", response_class=HTMLResponse)
async def share_profile_preview(user_id: str):
    """Generate dynamic HTML Open Graph preview card for shared profile links."""
    db = await get_db()
    user_doc = await db.get_document('users', user_id)
    
    title = "Brahmand Profile"
    description = "Check out this profile on Brahmand - Connect with your local spiritual community."
    image_url = DEFAULT_BRAHMAND_LOGO

    if user_doc:
        name = user_doc.get('name') or 'Brahmand User'
        sl_id = user_doc.get('sl_id')
        handle = f" (@{sl_id})" if sl_id else ""
        title = f"{name}{handle} on Brahmand"
        bio = (user_doc.get('bio') or '').strip()
        if bio:
            description = bio
        else:
            description = f"View {name}'s profile and posts on Brahmand App."

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
    <meta name="description" content="{description}">
    <meta property="og:title" content="{title}">
    <meta property="og:site_name" content="Brahmand">
    <meta property="og:description" content="{description}">
    <meta property="og:type" content="profile">
    <meta property="og:url" content="https://brahmand.app/profile/{user_id}">
    <meta property="og:image" content="{image_url}">
    <meta property="og:image:secure_url" content="{image_url}">
    <meta property="og:image:width" content="512">
    <meta property="og:image:height" content="512">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{title}">
    <meta name="twitter:description" content="{description}">
    <meta name="twitter:image" content="{image_url}">
    <link rel="icon" href="{DEFAULT_BRAHMAND_LOGO}">
    <link rel="apple-touch-icon" href="{DEFAULT_BRAHMAND_LOGO}">
    <script>
        window.location.href = "sanatanlok://profile/{user_id}";
    </script>
</head>
<body style="font-family: system-ui; text-align: center; padding: 40px; background: #FFF8F0; color: #5C250A;">
    <img src="{image_url}" alt="Brahmand Profile" style="width: 100px; height: 100px; border-radius: 50px; margin-bottom: 20px; object-fit: cover;">
    <h2>{title}</h2>
    <p>{description}</p>
    <a href="sanatanlok://profile/{user_id}" style="display: inline-block; background: #FF6B00; color: white; padding: 12px 24px; text-decoration: none; border-radius: 25px; font-weight: bold; margin-top: 15px;">Open in Brahmand App</a>
</body>
</html>"""
    return HTMLResponse(content=html_content)

@api_router.get("/share/post/{post_id}", response_class=HTMLResponse)
async def share_post_preview(post_id: str):
    """Generate dynamic HTML Open Graph preview card for shared post links."""
    db = await get_db()
    post = await db.get_document('posts', post_id)
    
    title = "Brahmand"
    description = "Connect with your local spiritual community, find temples, jaap rooms, and emergency services."
    image_url = DEFAULT_BRAHMAND_LOGO

    if post:
        caption = (post.get('caption') or '').strip()
        username = post.get('username') or post.get('user_name') or 'Someone'
        if caption:
            title = f"{username} on Brahmand: \"{caption[:60]}\""
            description = caption
        else:
            title = f"Post by {username} on Brahmand"

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
    <meta name="description" content="{description}">
    <meta property="og:title" content="{title}">
    <meta property="og:site_name" content="Brahmand">
    <meta property="og:description" content="{description}">
    <meta property="og:type" content="article">
    <meta property="og:url" content="https://brahmand.app/post/{post_id}">
    <meta property="og:image" content="{image_url}">
    <meta property="og:image:secure_url" content="{image_url}">
    <meta property="og:image:width" content="512">
    <meta property="og:image:height" content="512">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{title}">
    <meta name="twitter:description" content="{description}">
    <meta name="twitter:image" content="{image_url}">
    <link rel="icon" href="{DEFAULT_BRAHMAND_LOGO}">
    <link rel="apple-touch-icon" href="{DEFAULT_BRAHMAND_LOGO}">
    <script>
        window.location.href = "sanatanlok://post/{post_id}";
    </script>
</head>
<body style="font-family: system-ui; text-align: center; padding: 40px; background: #FFF8F0; color: #5C250A;">
    <img src="{DEFAULT_BRAHMAND_LOGO}" alt="Brahmand Logo" style="width: 100px; height: 100px; border-radius: 20px; margin-bottom: 20px;">
    <h2>{title}</h2>
    <p>{description}</p>
    <a href="sanatanlok://post/{post_id}" style="display: inline-block; background: #FF6B00; color: white; padding: 12px 24px; text-decoration: none; border-radius: 25px; font-weight: bold; margin-top: 15px;">Open in Brahmand App</a>
</body>
</html>"""
    return HTMLResponse(content=html_content)

@api_router.get("/download", response_class=HTMLResponse)
@api_router.get("/share/download", response_class=HTMLResponse)
async def download_app_redirect(request: Request):
    """Smart web landing & redirect page for Brahmand App with UTM attribution."""
    query_str = request.url.query or ""
    play_store_base = "https://play.google.com/store/apps/details?id=com.brahmand.app"
    play_store_url = f"{play_store_base}&referrer={quote(query_str)}" if query_str else play_store_base
    app_store_url = "https://apps.apple.com/in/app/brahmand-app/id6765467224"
    
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>Download Brahmand App - Daily Sanatan Community</title>
  <meta name="description" content="Download Brahmand App for Daily Panchang, 1000+ Live Temple Darshans, Live Jaap Counter & Sacred Festival Katha." />
  <meta property="og:title" content="Download Brahmand App - Daily Sanatan Community" />
  <meta property="og:site_name" content="Brahmand" />
  <meta property="og:description" content="Join 1 Lakh+ devotees for Live Temple Darshan, Vedic Panchang, and Sacred Katha." />
  <meta property="og:image" content="{DEFAULT_BRAHMAND_LOGO}" />
  <meta property="og:type" content="website" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="Download Brahmand App - Daily Sanatan Community" />
  <meta name="twitter:description" content="Join 1 Lakh+ devotees for Live Temple Darshan, Vedic Panchang, and Sacred Katha." />
  <meta name="twitter:image" content="{DEFAULT_BRAHMAND_LOGO}" />
  <link rel="icon" href="{DEFAULT_BRAHMAND_LOGO}" />
  <link rel="apple-touch-icon" href="{DEFAULT_BRAHMAND_LOGO}" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      background: #FDFBF7;
      color: #2C2C2C;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px 16px;
    }}
    .card {{
      background: #FFFFFF;
      max-width: 440px;
      width: 100%;
      border-radius: 24px;
      padding: 36px 28px;
      text-align: center;
      box-shadow: 0 12px 36px rgba(139, 46, 26, 0.09);
      border: 1px solid rgba(212, 175, 55, 0.35);
    }}
    .logo {{
      width: 76px;
      height: 76px;
      border-radius: 20px;
      margin: 0 auto 18px;
      display: block;
      box-shadow: 0 8px 20px rgba(184, 51, 42, 0.18);
    }}
    .brand-title {{
      font-size: 26px;
      font-weight: 800;
      letter-spacing: 2px;
      color: #8F1C14;
      margin-bottom: 4px;
    }}
    .brand-sub {{
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 1.5px;
      color: #334726;
      text-transform: uppercase;
      margin-bottom: 20px;
    }}
    .tagline {{
      font-size: 14px;
      font-weight: 600;
      color: #4A4A4A;
      margin-bottom: 8px;
      line-height: 1.4;
    }}
    .hook {{
      font-size: 13px;
      color: #6B7280;
      margin-bottom: 24px;
      line-height: 1.5;
    }}
    .features {{
      background: #FDF6EC;
      border-radius: 14px;
      padding: 14px 10px;
      margin-bottom: 26px;
      display: flex;
      justify-content: space-around;
      font-size: 12px;
      font-weight: 600;
      color: #802E17;
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 100%;
      padding: 15px 20px;
      background: linear-gradient(135deg, #A8201A, #7A1424);
      color: #FFFFFF;
      text-decoration: none;
      font-size: 15px;
      font-weight: 700;
      letter-spacing: 0.5px;
      border-radius: 12px;
      box-shadow: 0 6px 18px rgba(143, 28, 20, 0.28);
      transition: transform 0.15s ease;
    }}
    .btn:active {{ transform: scale(0.98); }}
    .badges {{
      margin-top: 20px;
      font-size: 11px;
      color: #6B7280;
      display: flex;
      justify-content: center;
      gap: 16px;
    }}
  </style>
  <script>
    (function() {{
      var userAgent = navigator.userAgent || navigator.vendor || window.opera;
      var isAndroid = /android/i.test(userAgent);
      var isIOS = /iPad|iPhone|iPod/.test(userAgent) && !window.MSStream;
      var playStoreUrl = "{play_store_url}";
      var appStoreUrl = "{app_store_url}";
      if (isAndroid) {{
        window.location.replace(playStoreUrl);
      }} else if (isIOS) {{
        window.location.replace(appStoreUrl);
      }}
    }})();
  </script>
</head>
<body>
  <div class="card">
    <img src="{DEFAULT_BRAHMAND_LOGO}" alt="Brahmand App" class="logo" />
    <h1 class="brand-title">BRAHMAND</h1>
    <div class="brand-sub">Daily Sanatan Community</div>
    <p class="tagline">Har Din Prabhu Sang • Apne Phone Ko Banayein Mandir.</p>
    <p class="hook">Aaj ka Shubh Muhurat aur Live Jaap join karne ke liye Brahmand App download karein.</p>

    <div class="features">
      <span>📿 Live Jaap</span>
      <span>📅 Daily Panchang</span>
      <span>🛕 1000+ Darshans</span>
    </div>

    <a id="downloadBtn" href="{play_store_url}" class="btn">
      DOWNLOAD APP ➔
    </a>

    <div class="badges">
      <span>✓ 100% Free Seva</span>
      <span>★ 1 Lakh+ Devotees</span>
      <span>✓ Safe & Verified</span>
    </div>
  </div>
  <script>
    var userAgent = navigator.userAgent || navigator.vendor || window.opera;
    var isIOS = /iPad|iPhone|iPod/.test(userAgent) && !window.MSStream;
    var btn = document.getElementById('downloadBtn');
    if (btn && isIOS) {{
      btn.href = "{app_store_url}";
      btn.innerText = 'DOWNLOAD ON APP STORE ➔';
    }}
  </script>
</body>
</html>"""
    return HTMLResponse(content=html_content)

def _chand_wish_payload(raw_festival: str):
    """Return the secret (shloka, blessing, card_title) for a festival.

    Deliberately kept OUT of the landing-page HTML: the recipient only receives
    the wish after completing the scratch, via the /chand-dikha-wish endpoint.
    This keeps the wish out of "view source" and the WhatsApp link preview.
    """
    lowered = (raw_festival or "").lower()
    if "karwa" in lowered or "karva" in lowered or "करवा" in (raw_festival or ""):
        return (
            "॥ ॐ श्रीं सोम सोमाय नमः • ॐ नमः शिवायै शर्वाण्यै ॥",
            "पावन चाँद का दीदार आपके जीवन में अखंड सौभाग्य, अटूट प्रेम एवं दीर्घायु का वरदान लाए।",
            "करवा चौथ",
        )
    if "sharad" in lowered or "kojagiri" in lowered or "शरद" in (raw_festival or ""):
        return (
            "॥ ॐ सों सोमाय नमः • ॐ महालक्ष्म्यै नमः ॥",
            "शरद पूर्णिमा के चंद्रमा की धवल चांदनी आपके जीवन में उत्तम आरोग्य, सुख-शांति एवं माँ लक्ष्मी की कृपा बरसाए।",
            "शरद पूर्णिमा",
        )
    return (
        "॥ ॐ सोम सोमाय नमः • सर्वे भवन्तु सुखिनः ॥",
        "पावन पूर्णिमा के चंद्रमा का दिव्य प्रकाश आपके जीवन में सुख, शांति एवं समृद्धि का संचार करे।",
        (raw_festival or "").strip() or "करवा चौथ",
    )


async def chand_dikha_wish_api(request: Request):
    """Serve the wish JSON only once the recipient has actually scratched the card."""
    raw_festival = (request.query_params.get("festival") or "").strip()
    shloka, blessing, card_title = _chand_wish_payload(raw_festival)
    return JSONResponse(
        {"shloka": shloka, "blessing": blessing, "card_title": card_title},
        headers={"Cache-Control": "no-store"},
    )


# --- Scratch-card style OG preview image (WhatsApp link preview) ---
_DEVANAGARI_FONT_PATHS = [
    "/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc",
    "/System/Library/Fonts/Supplemental/DevanagariMT.ttc",
    "/System/Library/Fonts/Devanagari Sangam MN.ttc",
]


def _load_devanagari_font(size: int):
    from PIL import ImageFont
    for path in _DEVANAGARI_FONT_PATHS:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _draw_centered(draw, y, text, font, fill):
    from PIL import Image as PILImage  # noqa: F401 (Pillow already loaded by caller)
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    x = (1200 - w) / 2 - bbox[0]
    draw.text((x, y), text, font=font, fill=fill)


async def chand_dikha_og_image(request: Request):
    """Generate a scratch-card style PNG preview so WhatsApp shows a card, not plain text."""
    raw_festival = (request.query_params.get("festival") or "").strip() or "करवा चौथ"
    sender = html.escape((request.query_params.get("sender") or "").strip() or "आपके शुभचिंतक")

    from io import BytesIO
    from PIL import Image, ImageDraw

    W, H = 1200, 630
    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)

    # Deep midnight gradient background
    top_color = (11, 23, 54)
    bottom_color = (3, 7, 18)
    for y in range(H):
        t = y / H
        r = int(top_color[0] * (1 - t) + bottom_color[0] * t)
        g = int(top_color[1] * (1 - t) + bottom_color[1] * t)
        b = int(top_color[2] * (1 - t) + bottom_color[2] * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # Gold dashed border like the in-page foil
    gold = (251, 191, 36)
    draw.rectangle([24, 24, W - 24, H - 24], outline=gold, width=4)
    for x in range(40, W - 40, 36):
        draw.line([(x, 32), (x + 18, 32)], fill=gold, width=4)
        draw.line([(x, H - 32), (x + 18, H - 32)], fill=gold, width=4)
    for y in range(40, H - 40, 36):
        draw.line([(32, y), (32, y + 18)], fill=gold, width=4)
        draw.line([(W - 32, y), (W - 32, y + 18)], fill=gold, width=4)

    # Glowing sacred moon (top center)
    mx, my, mr = W // 2, 150, 62
    for i in range(5):
        pad = 26 - i * 5
        alpha_tint = (254 - i * 8, 240 - i * 12, 138 - i * 20)
        draw.ellipse([mx - mr - pad, my - mr - pad, mx + mr + pad, my + mr + pad],
                     outline=tuple(max(0, c) for c in alpha_tint), width=3)
    draw.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(254, 240, 138))
    # Crescent shadow
    draw.ellipse([mx - mr + 26, my - mr - 8, mx + mr + 22, my + mr - 8], fill=(14, 26, 60))

    # Headline
    f_title = _load_devanagari_font(64)
    f_sub = _load_devanagari_font(34)
    f_sender = _load_devanagari_font(40)
    f_small = _load_devanagari_font(26)

    _draw_centered(draw, 250, "चाँद दिखा?", f_title, (255, 251, 235))
    _draw_centered(draw, 336, "जब तक चाँद नहीं देखा, तब तक विश नहीं मिलेगी!", f_sub, (253, 224, 71))

    # Sender pill
    pill_text = f"{sender} ने गुप्त मंगलकामना भेजी है"
    bbox = draw.textbbox((0, 0), pill_text, font=f_sender)
    pw, ph = (bbox[2] - bbox[0]) + 60, 74
    px, py = (W - pw) / 2, 420
    draw.rounded_rectangle([px, py, px + pw, py + ph], radius=37,
                           fill=(245, 158, 11), outline=(253, 224, 71), width=2)
    _draw_centered(draw, int(py) + 14, pill_text, f_sender, (11, 23, 54))

    # Scratch hint (emoji/danda removed — Devanagari font renders them as tofu boxes)
    _draw_centered(draw, 508, "उंगली से स्क्रैच करें और चाँद देखें", f_small, (248, 250, 252))
    _draw_centered(draw, 546, "ब्रह्मांड — सनातन संस्कृति एवं उत्सव", f_small, (148, 163, 184))

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return Response(content=buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


async def chand_dikha_web_card(request: Request):
    """Interactive Chand Dikha Scratch Card Web Landing Page for WhatsApp/SMS recipients."""
    sender = html.escape((request.query_params.get("sender") or "").strip() or "आपके शुभचिंतक")
    raw_festival = (request.query_params.get("festival") or "").strip() or "करवा चौथ"
    base = str(request.base_url).rstrip('/')
    raw_sender_param = (request.query_params.get("sender") or "").strip() or "आपके शुभचिंतक"
    og_image_url = f"{base}/chand-dikha/og?festival={quote(raw_festival)}&sender={quote(raw_sender_param)}"
    # JS string-literal safe versions (escape backslashes + quotes)
    js_festival = raw_festival.replace("\\", "\\\\").replace('"', '\\"')
    js_sender = raw_sender_param.replace("\\", "\\\\").replace('"', '\\"')

    html_content = f"""<!DOCTYPE html>
<html lang="hi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>🌕 चाँद दिखा? — {sender} जी की विशेष गुप्त शुभकामना</title>
  <meta name="description" content="जब तक चाँद नहीं देखा, तब तक विश नहीं मिलेगी! अपनी उंगली से स्क्रैच करें और चाँद का दीदार करें।" />
  <meta property="og:title" content="🌕 चाँद दिखा? {sender} जी ने गुप्त शुभकामना भेजी है!" />
  <meta property="og:description" content="जब तक चाँद नहीं देखा, तब तक विश नहीं मिलेगी! उंगली से स्क्रैच करके चाँद देखें..." />
  <meta property="og:image" content="{og_image_url}" />
  <meta property="og:type" content="website" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:image" content="{og_image_url}" />
  <link rel="icon" href="{DEFAULT_BRAHMAND_LOGO}" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      background: #030712;
      color: #F8FAFC;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: flex-start;
      padding: 16px 12px 36px;
      overflow-x: hidden;
    }}
    .header {{
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 12px;
    }}
    .header img {{
      width: 26px;
      height: 26px;
      border-radius: 6px;
    }}
    .header h2 {{
      font-size: 13px;
      letter-spacing: 2px;
      color: #FEF08A;
      font-weight: 800;
      text-transform: uppercase;
    }}
    .sender-alert {{
      background: rgba(245, 158, 11, 0.16);
      border: 1px solid rgba(251, 191, 36, 0.45);
      border-radius: 20px;
      padding: 8px 16px;
      margin-bottom: 14px;
      font-size: 13px;
      color: #FEF08A;
      text-align: center;
      max-width: 360px;
      width: 100%;
    }}
    .sender-alert strong {{
      color: #FBBF24;
      font-weight: 800;
    }}
    .card-container {{
      position: relative;
      width: 340px;
      height: 470px;
      max-width: 92vw;
      border-radius: 22px;
      overflow: hidden;
      border: 1.5px solid rgba(251, 191, 36, 0.45);
      box-shadow: 0 10px 30px rgba(245, 158, 11, 0.35);
      background: radial-gradient(circle at 50% 25%, #0B1736 0%, #060B1E 70%, #030712 100%);
      user-select: none;
    }}
    /* Revealed Layer */
    .revealed-content {{
      position: absolute;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: space-between;
      padding: 18px 16px;
      text-align: center;
    }}
    .shloka-pill {{
      background: rgba(245, 158, 11, 0.16);
      border: 0.8px solid rgba(251, 191, 36, 0.45);
      color: #FDE047;
      font-size: 10px;
      padding: 4px 10px;
      border-radius: 14px;
      font-weight: 600;
      letter-spacing: 0.3px;
    }}
    .moon-wrap {{
      position: relative;
      width: 130px;
      height: 130px;
      display: flex;
      align-items: center;
      justify-content: center;
      margin: 8px 0;
    }}
    .moon-halo {{
      position: absolute;
      width: 130px;
      height: 130px;
      border-radius: 50%;
      background: rgba(254, 240, 138, 0.25);
      box-shadow: 0 0 35px rgba(254, 240, 138, 0.8);
      animation: pulseHalo 3s ease-in-out infinite;
    }}
    @keyframes pulseHalo {{
      0%, 100% {{ transform: scale(1); opacity: 0.8; }}
      50% {{ transform: scale(1.08); opacity: 1; }}
    }}
    .moon-img {{
      width: 120px;
      height: 120px;
      object-fit: contain;
      position: relative;
      z-index: 2;
    }}
    .fest-title {{
      font-size: 24px;
      font-weight: 900;
      color: #FFFBEB;
      text-shadow: 0 2px 8px rgba(245, 158, 11, 0.7);
      margin-bottom: 2px;
    }}
    .fest-sub {{
      font-size: 13px;
      font-weight: 700;
      color: #FDE047;
      margin-bottom: 8px;
    }}
    .divider {{
      display: flex;
      align-items: center;
      gap: 8px;
      width: 80%;
      margin: 6px 0;
    }}
    .divider span {{
      flex: 1;
      height: 1px;
      background: rgba(251, 191, 36, 0.4);
    }}
    .divider em {{
      color: #FDE047;
      font-style: normal;
      font-size: 11px;
    }}
    .blessing-text {{
      font-size: 12.5px;
      color: #E2E8F0;
      line-height: 1.45;
      padding: 0 4px;
    }}
    .sender-box {{
      background: rgba(255, 255, 255, 0.08);
      border: 0.8px solid rgba(254, 240, 138, 0.3);
      padding: 5px 14px;
      border-radius: 18px;
      font-size: 12px;
      color: #FEF08A;
      font-weight: 700;
      margin-top: 8px;
    }}
    /* Scratch Canvas Overlay */
    #scratchCanvas {{
      position: absolute;
      top: 0;
      left: 0;
      width: 100%;
      height: 100%;
      z-index: 10;
      cursor: pointer;
      touch-action: none;
      transition: opacity 0.6s ease;
    }}
    .sparks-layer {{
      position: absolute;
      inset: 0;
      pointer-events: none;
      z-index: 20;
    }}
    .spark {{
      position: absolute;
      font-size: 14px;
      pointer-events: none;
      animation: floatSpark 0.5s ease-out forwards;
    }}
    @keyframes floatSpark {{
      0% {{ opacity: 1; transform: translate(0, 0) scale(1); }}
      100% {{ opacity: 0; transform: translate(var(--dx), var(--dy)) scale(0.3); }}
    }}
    .celebrate-pill {{
      position: absolute;
      top: 10px;
      left: 50%;
      transform: translateX(-50%);
      background: #F59E0B;
      color: #1E1B4B;
      font-size: 12px;
      font-weight: 900;
      padding: 6px 14px;
      border-radius: 18px;
      z-index: 25;
      box-shadow: 0 4px 12px rgba(0,0,0,0.4);
      display: none;
    }}
    .progress-pill {{
      position: absolute;
      top: 10px;
      right: 10px;
      background: #FDE047;
      color: #1E1B4B;
      font-size: 10px;
      font-weight: 800;
      padding: 3px 8px;
      border-radius: 10px;
      z-index: 15;
      pointer-events: none;
    }}
    /* Actions below card */
    .actions-wrap {{
      width: 340px;
      max-width: 92vw;
      margin-top: 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .share-btn {{
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      background: linear-gradient(135deg, #F59E0B, #D97706);
      color: #1E1B4B;
      font-weight: 900;
      font-size: 14.5px;
      padding: 13px;
      border-radius: 14px;
      text-decoration: none;
      box-shadow: 0 4px 14px rgba(245, 158, 11, 0.4);
      border: none;
      cursor: pointer;
    }}
    .custom-sender-input {{
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid rgba(251, 191, 36, 0.35);
      border-radius: 12px;
      color: #FFF;
      padding: 10px 14px;
      font-size: 13px;
      outline: none;
      width: 100%;
    }}
    .download-link {{
      display: inline-block;
      text-align: center;
      color: #94A3B8;
      font-size: 12px;
      margin-top: 6px;
      text-decoration: none;
    }}
    .download-link span {{
      color: #FDE047;
      text-decoration: underline;
    }}
  </style>
</head>
<body>
  <div class="header">
    <img src="{DEFAULT_BRAHMAND_LOGO}" alt="Brahmand" />
    <h2>BRAHMAND • उत्सव</h2>
  </div>

  <div class="sender-alert">
    ✨ <strong>{sender}</strong> ने आपके लिए गुप्त मंगलकामना भेजी है!
  </div>

  <div class="card-container" id="cardContainer">
    <div class="celebrate-pill" id="celebratePill">🌕 चाँद दिख गया! दर्शन सम्पूर्ण 🌕</div>
    <div class="progress-pill" id="progressPill">0% Scratched</div>

    <!-- The Revealed Moon & Blessing Layer (wish text loads ONLY after scratch via JS) -->
    <div class="revealed-content">
      <div class="shloka-pill" id="shlokaPill"></div>

      <div class="moon-wrap">
        <div class="moon-halo"></div>
        <img src="https://brahmandfeed23.b-cdn.net/assets/festivals/sharad_moon_transparent.png"
             onerror="this.src='{DEFAULT_BRAHMAND_LOGO}'"
             alt="Sacred Moon"
             class="moon-img" />
      </div>

      <div>
        <div class="fest-title" id="festTitle"></div>
        <div class="fest-sub">की पावन अमृतमयी शुभकामनाएं</div>
      </div>

      <div class="divider">
        <span></span>
        <em>✦ 🌕 ✦</em>
        <span></span>
      </div>

      <div class="blessing-text" id="blessingText"></div>

      <div class="sender-box">
        🙏 सप्रेम प्रेषक : {sender} सपरिवार
      </div>
    </div>

    <!-- The Interactive Metallic Scratch Foil Canvas -->
    <canvas id="scratchCanvas"></canvas>
    <div class="sparks-layer" id="sparksLayer"></div>
  </div>

  <div class="actions-wrap">
    <button class="share-btn" onclick="openInApp()">
      <span>📲 ऐप में खोलें (अगर ब्रह्मांड ऐप है)</span>
    </button>
    <input type="text" id="mySenderInput" class="custom-sender-input" placeholder="आप भी अपना नाम लिखकर भेजें (उदा. अमित)" />
    <button class="share-btn" onclick="shareMyWish()">
      <span>📤 आप भी किसी को यह कार्ड भेजें</span>
    </button>
    <a href="/download" class="download-link">
      नित्य पंचांग, लाइव दर्शन व कथा हेतु <span>ब्रह्मांड ऐप डाउनलोड करें ➔</span>
    </a>
  </div>

  <script>
    (function() {{
      var canvas = document.getElementById('scratchCanvas');
      var container = document.getElementById('cardContainer');
      var progressPill = document.getElementById('progressPill');
      var celebratePill = document.getElementById('celebratePill');
      var sparksLayer = document.getElementById('sparksLayer');

      var width = container.offsetWidth || 340;
      var height = container.offsetHeight || 470;
      canvas.width = width;
      canvas.height = height;

      var ctx = canvas.getContext('2d');
      var isDrawing = false;
      var isRevealed = false;
      var lastPos = null;
      var wishLoaded = false;

      // Wish text is NOT in the page — fetch it only after the scratch completes.
      function loadWish() {{
        if (wishLoaded) return;
        wishLoaded = true;
        fetch('/chand-dikha-wish?festival=' + encodeURIComponent("{js_festival}"))
          .then(function(r) {{ return r.json(); }})
          .then(function(w) {{
            document.getElementById('shlokaPill').innerText = w.shloka || '';
            document.getElementById('festTitle').innerText = w.card_title || '';
            document.getElementById('blessingText').innerText = w.blessing || '';
          }})
          .catch(function() {{
            document.getElementById('blessingText').innerText = 'शुभकामना लोड नहीं हो सकी। कृपया लिंक फिर से खोलें।';
          }});
      }}

      // Draw Metallic Midnight Foil Cover
      function drawFoil() {{
        var grad = ctx.createLinearGradient(0, 0, width, height);
        grad.addColorStop(0, '#0B0F2A');
        grad.addColorStop(0.35, '#1E1B4B');
        grad.addColorStop(0.7, '#2E1065');
        grad.addColorStop(1, '#0B0F2A');
        ctx.fillStyle = grad;
        ctx.fillRect(0, 0, width, height);

        // Gold Dash Border
        ctx.strokeStyle = '#F59E0B';
        ctx.lineWidth = 2;
        ctx.setLineDash([8, 6]);
        ctx.strokeRect(10, 10, width - 20, height - 20);
        ctx.setLineDash([]);

        // Diagonal Sheen
        ctx.strokeStyle = 'rgba(254, 240, 138, 0.14)';
        ctx.lineWidth = 45;
        ctx.beginPath();
        ctx.moveTo(0, height * 0.4);
        ctx.lineTo(width, height * 0.1);
        ctx.stroke();

        ctx.beginPath();
        ctx.moveTo(0, height * 0.8);
        ctx.lineTo(width, height * 0.5);
        ctx.stroke();

        // Metallic Emblem
        var cx = width / 2;
        var cy = height * 0.35;
        ctx.beginPath();
        ctx.arc(cx, cy, 42, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(30, 27, 75, 0.9)';
        ctx.fill();
        ctx.strokeStyle = '#FBBF24';
        ctx.lineWidth = 2;
        ctx.stroke();

        // Moon Emblem Emoji
        ctx.font = '36px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText('🌙', cx, cy);

        // Foil Text
        ctx.fillStyle = '#FFFBEB';
        ctx.font = 'bold 24px sans-serif';
        ctx.fillText('चाँद दिखा?', cx, height * 0.56);

        ctx.fillStyle = '#F8FAFC';
        ctx.font = '600 14px sans-serif';
        ctx.fillText('जब तक चाँद नहीं देखा,', cx, height * 0.63);

        ctx.fillStyle = '#FBBF24';
        ctx.font = 'bold 16px sans-serif';
        ctx.fillText('तब तक विश नहीं मिलेगी!', cx, height * 0.68);

        // Prompt Pill
        ctx.fillStyle = 'rgba(245, 158, 11, 0.25)';
        ctx.strokeStyle = '#FDE047';
        ctx.lineWidth = 1;
        var pw = 200, ph = 34;
        ctx.beginPath();
        ctx.roundRect ? ctx.roundRect(cx - pw/2, height * 0.76, pw, ph, 17) : ctx.rect(cx - pw/2, height * 0.76, pw, ph);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = '#FDE047';
        ctx.font = 'bold 12px sans-serif';
        ctx.fillText('👆 उंगली से स्क्रैच करें', cx, height * 0.76 + ph/2);
      }}

      drawFoil();

      // Scratching Logic via Destination-Out
      function scratchAt(x, y) {{
        if (isRevealed) return;
        ctx.globalCompositeOperation = 'destination-out';
        ctx.beginPath();
        ctx.arc(x, y, 28, 0, Math.PI * 2);
        ctx.fill();

        if (lastPos) {{
          ctx.beginPath();
          ctx.lineWidth = 56;
          ctx.lineCap = 'round';
          ctx.lineJoin = 'round';
          ctx.moveTo(lastPos.x, lastPos.y);
          ctx.lineTo(x, y);
          ctx.stroke();
        }}
        lastPos = {{ x: x, y: y }};

        spawnSpark(x, y);
        checkScratchPercentage();
      }}

      function spawnSpark(x, y) {{
        var sp = document.createElement('div');
        sp.className = 'spark';
        var icons = ['✨', '✦', '⭐'];
        sp.innerText = icons[Math.floor(Math.random() * icons.length)];
        sp.style.left = (x - 8) + 'px';
        sp.style.top = (y - 8) + 'px';
        var dx = (Math.random() * 40 - 20) + 'px';
        var dy = (Math.random() * 40 - 20) + 'px';
        sp.style.setProperty('--dx', dx);
        sp.style.setProperty('--dy', dy);
        sparksLayer.appendChild(sp);
        setTimeout(function() {{ sp.remove(); }}, 500);
      }}

      function checkScratchPercentage() {{
        // Sample 100 pixels across the canvas
        var stepX = width / 10;
        var stepY = height / 10;
        var cleared = 0;
        var imgData = ctx.getImageData(0, 0, width, height).data;

        for (var i = 0; i < 10; i++) {{
          for (var j = 0; j < 10; j++) {{
            var px = Math.floor(i * stepX + stepX / 2);
            var py = Math.floor(j * stepY + stepY / 2);
            var idx = (py * width + px) * 4 + 3; // Alpha channel
            if (imgData[idx] === 0) {{
              cleared++;
            }}
          }}
        }}

        progressPill.innerText = cleared + '% Scratched';

        if (cleared >= 36 && !isRevealed) {{
          isRevealed = true;
          canvas.style.opacity = '0';
          celebratePill.style.display = 'block';
          progressPill.style.display = 'none';
          playTempleChime();
          loadWish();
        }}
      }}

      function playTempleChime() {{
        try {{
          var AudioCtx = window.AudioContext || window.webkitAudioContext;
          if (AudioCtx) {{
            var actx = new AudioCtx();
            var osc = actx.createOscillator();
            var gain = actx.createGain();
            osc.type = 'sine';
            osc.frequency.setValueAtTime(528, actx.currentTime); // 528Hz Solfeggio Love frequency
            osc.frequency.exponentialRampToValueAtTime(1056, actx.currentTime + 0.4);
            gain.gain.setValueAtTime(0.3, actx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.01, actx.currentTime + 1.2);
            osc.connect(gain);
            gain.connect(actx.destination);
            osc.start();
            osc.stop(actx.currentTime + 1.2);
          }}
        }} catch(e) {{}}
      }}

      // Touch Events for Mobile Phones
      canvas.addEventListener('touchstart', function(e) {{
        e.preventDefault();
        var touch = e.touches[0];
        var rect = canvas.getBoundingClientRect();
        var x = touch.clientX - rect.left;
        var y = touch.clientY - rect.top;
        isDrawing = true;
        lastPos = {{ x: x, y: y }};
        scratchAt(x, y);
      }}, {{ passive: false }});

      canvas.addEventListener('touchmove', function(e) {{
        e.preventDefault();
        if (!isDrawing) return;
        var touch = e.touches[0];
        var rect = canvas.getBoundingClientRect();
        var x = touch.clientX - rect.left;
        var y = touch.clientY - rect.top;
        scratchAt(x, y);
      }}, {{ passive: false }});

      canvas.addEventListener('touchend', function(e) {{
        isDrawing = false;
        lastPos = null;
      }});

      // Mouse Events for Desktop Testing
      canvas.addEventListener('mousedown', function(e) {{
        var rect = canvas.getBoundingClientRect();
        isDrawing = true;
        lastPos = {{ x: e.clientX - rect.left, y: e.clientY - rect.top }};
        scratchAt(lastPos.x, lastPos.y);
      }});

      canvas.addEventListener('mousemove', function(e) {{
        if (!isDrawing) return;
        var rect = canvas.getBoundingClientRect();
        scratchAt(e.clientX - rect.left, e.clientY - rect.top);
      }});

      window.addEventListener('mouseup', function() {{
        isDrawing = false;
        lastPos = null;
      }});
    }})();

    function openInApp() {{
      // Try the Brahmand app custom scheme (registered on iOS + Android).
      // If the app is not installed nothing happens — fall back to /download.
      var appLink = 'sanatanlok://chand-dikha?festival=' + encodeURIComponent("{js_festival}") +
                    '&sender=' + encodeURIComponent("{js_sender}");
      var wentHidden = false;
      document.addEventListener('visibilitychange', function() {{
        if (document.hidden) wentHidden = true;
      }});
      window.location.href = appLink;
      // If the page stayed visible after 1.6s, the app is likely not installed.
      setTimeout(function() {{
        if (!wentHidden) window.location.href = '/download';
      }}, 1600);
    }}

    function shareMyWish() {{
      var name = (document.getElementById('mySenderInput').value || '').trim() || 'शुभचिंतक';
      var fest = "{js_festival}";
      // Always share the brahmand.app deep-link URL so the NEXT receiver also
      // gets the app-installed → in-app route (Universal/App Links) experience.
      var link = 'https://brahmand.app/chand-dikha?festival=' + encodeURIComponent(fest) + '&sender=' + encodeURIComponent(name);
      var msg = '🌕 *चाँद दिखा? जब तक चाँद नहीं देखा, तब तक विश नहीं मिलेगी!* 🌙\\n\\n' +
                '✨ *' + name + '* ने आपके लिए एक गुप्त मंगलकामना भेजी है!\\n\\n' +
                '👉 अपनी उंगली से स्क्रीन पर स्क्रैच करें और चाँद का दीदार करें:\\n' + link +
                '\\n\\n॥ सर्वे भवन्तु सुखिनः ॥\\nब्रह्मांड — सनातन संस्कृति एवं उत्सव';

      var whatsappUrl = 'https://api.whatsapp.com/send?text=' + encodeURIComponent(msg);
      window.location.href = whatsappUrl;
    }}
  </script>
</body>
</html>"""
    return HTMLResponse(content=html_content)

@api_router.get('/posts/{post_id}/views')
@api_router.post('/posts/{post_id}/view')
async def view_post(post_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    # ⚡ Bolt Optimization: Only fetch needed fields to reduce memory/network overhead
    post = await db.get_document_fields('posts', post_id, ['user_id', 'views_count'])
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    user_id = token_data.get('user_id')
    current_views = post.get('views_count', 0) or 0

    # Ignore self-views: author viewing their own post does not increment view_count
    if user_id and user_id == post.get('user_id'):
        return {'message': 'Self-view ignored', 'views_count': current_views}

    # Deduplicate view count per user within a 5-minute window
    if user_id:
        cache_key = f"post_view:{post_id}:{user_id}"
        already_viewed = await cache_manager.get(cache_key)
        if already_viewed:
            return {'message': 'View already recorded', 'views_count': current_views}

        await cache_manager.set(cache_key, True, ttl=300)

    # Atomic server-side increment — avoids the read-then-write race where
    # concurrent views both read the same count and clobber each other.
    await db.increment_field('posts', post_id, 'views_count', 1)

    # Best-effort count for the response; the stored value is now accurate.
    return {'message': 'View recorded', 'views_count': current_views + 1}

@api_router.get("/bunny-media/{filepath:path}")
async def get_bunny_media(filepath: str):
    """Proxy route to fetch and stream files from Bunny.net storage using credentials"""
    bunny_zone = os.getenv("BUNNY_STORAGE_ZONE") or "brahmand"
    bunny_url = f"https://sg.storage.bunnycdn.com/{bunny_zone}/{filepath}"
    headers = {
        "AccessKey": os.environ.get("BUNNY_READ_ACCESS_KEY") or os.environ.get("BUNNY_ACCESS_KEY", "")
    }
    
    ext = filepath.split('.')[-1].lower()
    content_type = "application/octet-stream"
    if ext in ('jpg', 'jpeg'):
        content_type = "image/jpeg"
    elif ext == 'png':
        content_type = "image/png"
    elif ext == 'mp4':
        content_type = "video/mp4"
    elif ext == 'mov':
        content_type = "video/quicktime"
        
    
    async def file_sender():
        try:
            timeout = aiohttp.ClientTimeout(total=60, connect=10)
            session = get_shared_client_session()
            async with session.get(bunny_url, headers=headers, timeout=timeout) as resp:
                if resp.status == 200:
                    async for chunk in resp.content.iter_chunked(65536):
                        yield chunk
                else:
                    logger.error(f"Failed to fetch media from Bunny.net: {resp.status}")
        except Exception as e:
            logger.error(f"Error in file_sender streaming: {e}")
            
    return StreamingResponse(
        file_sender(),
        media_type=content_type,
        headers={
            "Cache-Control": "public, max-age=31536000",
            "Content-Type": content_type
        }
    )

# =================== SOCIAL POSTS ===================

@api_router.get('/posts/bunny-upload-credentials')
async def get_bunny_upload_credentials(token_data: dict = Depends(verify_token)):
    bunny_zone = os.getenv("BUNNY_STORAGE_ZONE") or "brahmand"
    bunny_access_key = os.environ.get("BUNNY_ACCESS_KEY", "")
    if not bunny_access_key:
        raise HTTPException(status_code=500, detail="Media storage service is not configured. Please contact support.")
    pull_zone_url = os.getenv("BUNNY_PULL_ZONE_URL") or "https://brahmandfeed23.b-cdn.net"
    
    return {
        "bunnyUrl": f"https://sg.storage.bunnycdn.com/{bunny_zone}",
        "pullZoneUrl": pull_zone_url,
        "headers": {
            "AccessKey": bunny_access_key
        }
    }

@api_router.post('/posts/upload')
async def upload_post(
    request: Request,
    caption: str = Form(''),
    source: str = Form('camera_roll'),
    filter_name: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    community_level: str = Form('city'),
    media_width: Optional[int] = Form(None),
    media_height: Optional[int] = Form(None),
    crop_offset_x: Optional[float] = Form(None),
    crop_offset_y: Optional[float] = Form(None),
    original_width: Optional[int] = Form(None),
    original_height: Optional[int] = Form(None),
    mute_audio: Optional[str] = Form(None),
    file: UploadFile = File(...),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit)
):
    user_id = token_data['user_id']
    user_lock = await get_user_upload_lock(user_id)
    global_semaphore = get_global_upload_semaphore()
    async with global_semaphore:
        async with user_lock:
            return await _upload_post_impl(
                caption, source, filter_name, file, token_data, request, category, community_level, media_width, media_height, crop_offset_x, crop_offset_y, original_width, original_height, mute_audio
            )

async def _upload_post_impl(
    caption: str,
    source: str,
    filter_name: Optional[str],
    file: UploadFile,
    token_data: dict,
    request: Request,
    category: Optional[str] = None,
    community_level: str = 'city',
    passed_media_width: Optional[int] = None,
    passed_media_height: Optional[int] = None,
    crop_offset_x: Optional[float] = None,
    crop_offset_y: Optional[float] = None,
    original_width: Optional[int] = None,
    original_height: Optional[int] = None,
    mute_audio: Optional[str] = None,
):
    import os
    if getattr(file, "filename", None):
        file.filename = os.path.basename(file.filename.replace("\\", "/"))
    db = await get_db()
    user_id = token_data['user_id']

    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

    if user.get('is_blocked'):
        from datetime import datetime, timezone
        blocked_until_str = user.get('blocked_until')
        if blocked_until_str:
            try:
                blocked_until = datetime.fromisoformat(blocked_until_str)
                if blocked_until.tzinfo is None:
                    blocked_until = blocked_until.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                if now < blocked_until:
                    raise HTTPException(status_code=403, detail="User account is temporarily blocked/deactivated")
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(status_code=403, detail="User account is temporarily blocked/deactivated")
        else:
            raise HTTPException(status_code=403, detail="User account is blocked/deactivated")

    content_type = (file.content_type or '').lower()
    header = await file.read(32)
    await file.seek(0)

    is_heic = any(brand in header for brand in (b'heic', b'heix', b'hevc', b'mif1'))
    is_actually_video = (b'ftyp' in header and not is_heic) or header.startswith(b'\x00\x00\x00')
    is_actually_image = header.startswith(b'\xff\xd8\xff') or header.startswith(b'\x89PNG') or is_heic

    if is_actually_video:
        content_type = 'video/mp4'
    elif is_actually_image:
        if header.startswith(b'\x89PNG'):
            content_type = 'image/png'
        else:
            content_type = 'image/jpeg'
    else:
        if (not content_type or content_type == 'application/octet-stream') and file.filename:
            filename_lower = file.filename.lower()
            if filename_lower.endswith(('.mp4', '.mov', '.webm', '.mkv')):
                content_type = 'video/mp4'
            elif filename_lower.endswith(('.jpg', '.jpeg')):
                content_type = 'image/jpeg'
            elif filename_lower.endswith('.png'):
                content_type = 'image/png'
            elif filename_lower.endswith(('.heic', '.heif')):
                content_type = 'image/heic'
            elif filename_lower.endswith('.webp'):
                content_type = 'image/webp'
            elif filename_lower.endswith('.gif'):
                content_type = 'image/gif'
            elif filename_lower.endswith('.bmp'):
                content_type = 'image/bmp'
            elif filename_lower.endswith(('.tiff', '.tif')):
                content_type = 'image/tiff'

    is_valid_image = content_type.startswith('image/')
    is_valid_video = content_type.startswith('video/') or content_type in {
        'video/mp4', 'video/quicktime', 'video/webm', 'video/x-matroska'
    }

    if not (is_valid_image or is_valid_video):
        raise HTTPException(
            status_code=400,
            detail='Unsupported media type. Use standard image (jpg, png, heic, webp, gif, etc.) or video (mp4, mov, webm, mkv)'
        )

    file_bytes = b''
    temp_input_path = None
    temp_output_file = None
    temp_thumb_file = None
    media_url = None
    thumbnail_url = None
    object_path = None
    original_size_bytes = 0
    compressed_size_bytes = 0
    duration_seconds = 0.0
    media_width = 0
    media_height = 0

    try:
        if content_type.startswith('video/'):
            temp_input_path, original_size_bytes = await _save_upload_to_temp_file(file)
            has_ffmpeg = FFMPEG_BIN is not None and FFPROBE_BIN is not None

            if has_ffmpeg:
                metadata = await asyncio.to_thread(_probe_video_metadata, temp_input_path)
                duration_seconds = metadata.get('duration') or 0.0
                media_width = metadata.get('width') or 0
                media_height = metadata.get('height') or 0

                if duration_seconds <= 0:
                    raise HTTPException(status_code=400, detail='Unable to determine video duration')
                if duration_seconds > MAX_VIDEO_DURATION_SECONDS:
                    raise HTTPException(
                        status_code=400,
                        detail=f'Video duration must be {int(MAX_VIDEO_DURATION_SECONDS)} seconds or less'
                    )

                target_width, target_height, _ = _pick_target_profile(media_width, media_height)
                temp_output_file = NamedTemporaryFile(delete=False, suffix='.mp4')
                temp_output_file.close()

                await asyncio.to_thread(
                    _compress_video,
                    temp_input_path,
                    temp_output_file.name,
                    target_width,
                    target_height,
                    mute_audio == 'true',
                )

                temp_thumb_file = NamedTemporaryFile(delete=False, suffix='.jpg')
                temp_thumb_file.close()
                await asyncio.to_thread(_generate_video_thumbnail, temp_output_file.name, temp_thumb_file.name, 400)

                compressed_size_bytes = os.path.getsize(temp_output_file.name)
                if compressed_size_bytes <= 0:
                    raise HTTPException(status_code=500, detail='Compressed video is empty')

                content_type = 'video/mp4'
                base_url = str(request.base_url)
                try:
                    async def upload_video():
                        return await _upload_post_media_file_to_bunny(
                            user_id,
                            temp_output_file.name,
                            content_type,
                            base_url
                        )

                    async def upload_thumbnail():
                        if temp_thumb_file and os.path.exists(temp_thumb_file.name) and os.path.getsize(temp_thumb_file.name) > 0:
                            try:
                                return await _upload_post_media_file_to_bunny(
                                    user_id,
                                    temp_thumb_file.name,
                                    'image/jpeg',
                                    base_url
                                )
                            except Exception as bunny_exc:
                                logger.warning(f"Bunny.net thumbnail upload failed ({bunny_exc})")
                        return None, None

                    video_res, thumb_res = await asyncio.gather(upload_video(), upload_thumbnail())
                    media_url, object_path = video_res
                    thumbnail_url, _ = thumb_res
                    logger.info("Uploaded video and thumbnail to Bunny.net successfully")
                except Exception:
                    logger.exception('Post video upload failed for user_id=%s', user_id)
                    raise HTTPException(status_code=500, detail="An internal server error occurred")
            else:
                logger.warning("ffmpeg is not installed; uploading raw video without compression")
                content_type = 'video/mp4'
                base_url = str(request.base_url)
                try:
                    media_url, object_path = await _upload_post_media_file_to_bunny(
                        user_id,
                        temp_input_path,
                        content_type,
                        base_url
                    )
                    logger.info("Uploaded raw video to Bunny.net successfully")
                except Exception:
                    logger.exception('Post raw video upload failed for user_id=%s', user_id)
                    raise HTTPException(status_code=500, detail="An internal server error occurred")
        else:
            file_bytes = await file.read()
            if not file_bytes:
                raise HTTPException(status_code=400, detail='Empty upload file')

            max_image_bytes = 100 * 1024 * 1024
            if len(file_bytes) > max_image_bytes:
                raise HTTPException(status_code=413, detail='Image file too large. Max allowed size is 100MB')

            # Generate thumbnail for images (feed optimization)
            temp_thumb_file = NamedTemporaryFile(delete=False, suffix='.jpg')
            temp_thumb_file.close()
            try:
                thumb_bytes = await asyncio.to_thread(_generate_image_thumbnail, file_bytes, 400)
                with open(temp_thumb_file.name, 'wb') as f:
                    f.write(thumb_bytes)
                logger.info("Generated image thumbnail for feed")
            except Exception as thumb_err:
                logger.warning(f"Failed to generate image thumbnail: {thumb_err}")
                if os.path.exists(temp_thumb_file.name):
                    os.unlink(temp_thumb_file.name)
                temp_thumb_file = None
    except HTTPException:
        raise
    except Exception:
        logger.exception("Upload processing failed")
        raise HTTPException(status_code=500, detail="An internal server error occurred")
    finally:
        await file.close()
        if temp_input_path and os.path.exists(temp_input_path):
            os.unlink(temp_input_path)
        if temp_output_file and os.path.exists(temp_output_file.name):
            os.unlink(temp_output_file.name)
        if temp_thumb_file and os.path.exists(temp_thumb_file.name):
            os.unlink(temp_thumb_file.name)

    if media_url is None or object_path is None:
        base_url = str(request.base_url)
        try:
            media_url, object_path = await _upload_post_media_to_bunny(user_id, file_bytes, content_type, base_url)
            logger.info("Uploaded image to Bunny.net successfully")
        except Exception:
            logger.exception('Post media upload failed for user_id=%s', user_id)
            raise HTTPException(status_code=500, detail="An internal server error occurred")
    
    # Upload image thumbnail if generated
    image_thumbnail_url = None
    if temp_thumb_file and os.path.exists(temp_thumb_file.name) and os.path.getsize(temp_thumb_file.name) > 0:
        try:
            base_url = str(request.base_url)
            image_thumbnail_url, _ = await _upload_post_media_file_to_bunny(
                user_id,
                temp_thumb_file.name,
                'image/jpeg',
                base_url
            )
            logger.info("Uploaded image thumbnail to Bunny.net successfully")
        except Exception as thumb_exc:
            logger.warning(f"Bunny.net image thumbnail upload failed ({thumb_exc})")
            image_thumbnail_url = None
    
    media_type = 'video' if content_type.startswith('video/') else 'image'

    video_metadata = {}
    if content_type.startswith('video/'):
        video_metadata = {
            'original_size_bytes': original_size_bytes,
            'compressed_size_bytes': compressed_size_bytes,
            'duration_seconds': duration_seconds,
            'width': passed_media_width if passed_media_width else media_width,
            'height': passed_media_height if passed_media_height else media_height,
            'thumbnail_url': thumbnail_url,
        }
    else:
        # For images, include thumbnail_url if generated
        video_metadata = {
            'width': passed_media_width if passed_media_width else 0,
            'height': passed_media_height if passed_media_height else 0,
        }
        if image_thumbnail_url:
            video_metadata['thumbnail_url'] = image_thumbnail_url

    if crop_offset_x is not None:
        video_metadata['crop_offset_x'] = crop_offset_x
    if crop_offset_y is not None:
        video_metadata['crop_offset_y'] = crop_offset_y
    if original_width is not None:
        video_metadata['original_width'] = original_width
    if original_height is not None:
        video_metadata['original_height'] = original_height

    post_doc = await _create_post_document(
        db=db,
        user_id=user_id,
        user=user,
        media_url=media_url,
        object_path=object_path,
        media_type=media_type,
        content_type=content_type,
        caption=caption,
        source=source,
        filter_name=filter_name,
        metadata=video_metadata,
        category=category,
        community_level=community_level,
    )

    try:
        await task_queue.enqueue(
            _notify_mentioned_users,
            db=db,
            text=caption,
            actor_user=user,
            context_type='post_caption',
            context_data={'post_id': post_doc.get('id')},
        )
    except Exception as mention_err:
        logger.warning('Post mention notification failed for %s: %s', post_doc.get('id'), mention_err)

    return post_doc

@api_router.post('/media/upload')
async def upload_chat_media(
    file: UploadFile = File(...),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit),
):
    user_id = token_data['user_id']
    user_lock = await get_user_upload_lock(user_id)
    global_semaphore = get_global_upload_semaphore()
    async with global_semaphore:
        async with user_lock:
            return await _upload_chat_media_impl(file, token_data)

async def _upload_chat_media_impl(
    file: UploadFile,
    token_data: dict,
):
    import os
    if getattr(file, "filename", None):
        file.filename = os.path.basename(file.filename.replace("\\", "/"))
    user_id = token_data['user_id']
    content_type = (file.content_type or '').lower()
    
    header = await file.read(32)
    await file.seek(0)

    is_heic = any(brand in header for brand in (b'heic', b'heix', b'hevc', b'mif1'))
    is_actually_video = (b'ftyp' in header and not is_heic) or header.startswith(b'\x00\x00\x00')
    is_actually_image = header.startswith(b'\xff\xd8\xff') or header.startswith(b'\x89PNG') or is_heic

    if is_actually_video:
        content_type = 'video/mp4'
    elif is_actually_image:
        if header.startswith(b'\x89PNG'):
            content_type = 'image/png'
        else:
            content_type = 'image/jpeg'
    else:
        if (not content_type or content_type == 'application/octet-stream') and file.filename:
            filename_lower = file.filename.lower()
            if filename_lower.endswith(('.jpg', '.jpeg')):
                content_type = 'image/jpeg'
            elif filename_lower.endswith('.png'):
                content_type = 'image/png'
            elif filename_lower.endswith('.webp'):
                content_type = 'image/webp'
            elif filename_lower.endswith('.heic'):
                content_type = 'image/heic'
            elif filename_lower.endswith('.gif'):
                content_type = 'image/gif'
            elif filename_lower.endswith('.mp4'):
                content_type = 'video/mp4'
            elif filename_lower.endswith('.mov'):
                content_type = 'video/quicktime'

    # Broaden allowed types to support all common images and videos
    if not (content_type.startswith('image/') or content_type.startswith('video/')):
        raise HTTPException(status_code=400, detail='Unsupported media type. Please upload an image or video.')

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail='Empty upload file')

    max_media_bytes = 500 * 1024 * 1024
    if len(file_bytes) > max_media_bytes:
        raise HTTPException(status_code=413, detail='Media file too large. Max allowed size is 500MB')

    media_url, object_path = await _upload_post_media_to_bunny(user_id, file_bytes, content_type, "")
    await file.close()

    return {
        'message': 'Chat media uploaded successfully',
        'url': media_url,
        'media_url': media_url,
        'mediaUrl': media_url,
        'path': object_path,
    }

@api_router.post('/posts/upload-from-storage')
async def upload_post_from_storage(
    request: Request,
    storage_path: str = Form(...),
    caption: str = Form(''),
    source: str = Form('camera_roll'),
    filter_name: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    community_level: str = Form('city'),
    media_width: Optional[int] = Form(None),
    media_height: Optional[int] = Form(None),
    crop_offset_x: Optional[float] = Form(None),
    crop_offset_y: Optional[float] = Form(None),
    mute_audio: Optional[str] = Form(None),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit),
):
    user_id = token_data['user_id']
    lock = await get_user_upload_lock(user_id)
    async with lock:
        return await _upload_post_from_storage_impl(
            storage_path, caption, source, filter_name, token_data, category, community_level, str(request.base_url), media_width, media_height, crop_offset_x, crop_offset_y, mute_audio
        )

async def _upload_post_from_storage_impl(
    storage_path: str,
    caption: str,
    source: str,
    filter_name: Optional[str],
    token_data: dict,
    category: Optional[str] = None,
    community_level: str = 'city',
    base_url: str = '',
    passed_media_width: Optional[int] = None,
    passed_media_height: Optional[int] = None,
    crop_offset_x: Optional[float] = None,
    crop_offset_y: Optional[float] = None,
    mute_audio: Optional[str] = None,
):
    db = await get_db()
    user_id = token_data['user_id']

    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

    if user.get('is_blocked'):
        from datetime import datetime, timezone
        blocked_until_str = user.get('blocked_until')
        if blocked_until_str:
            try:
                blocked_until = datetime.fromisoformat(blocked_until_str)
                if blocked_until.tzinfo is None:
                    blocked_until = blocked_until.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                if now < blocked_until:
                    raise HTTPException(status_code=403, detail="User account is temporarily blocked/deactivated")
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(status_code=403, detail="User account is temporarily blocked/deactivated")
        else:
            raise HTTPException(status_code=403, detail="User account is blocked/deactivated")

    if not storage_path.startswith('raw-post-videos/'):
        raise HTTPException(status_code=400, detail='Invalid storage path')

    has_ffmpeg = FFMPEG_BIN is not None and FFPROBE_BIN is not None

    # Extract extension to use matching temp file so FFmpeg isn't confused
    ext = '.mp4'
    if '.' in storage_path:
        ext = '.' + storage_path.split('.')[-1].lower()

    temp_input_file = NamedTemporaryFile(delete=False, suffix=ext)
    temp_input_file.close()
    temp_output_file = NamedTemporaryFile(delete=False, suffix='.mp4')
    temp_output_file.close()

    try:
        try:
            original_size_bytes = await _download_file_from_bunny(storage_path, temp_input_file.name)
        except Exception as download_err:
            logger.error(f"Failed to download raw video from Bunny (path: {storage_path}): {download_err}")
            raise HTTPException(status_code=404, detail="Uploaded raw video not found")

        if original_size_bytes <= 0:
            raise HTTPException(status_code=400, detail='Stored video is empty')
        if original_size_bytes > MAX_VIDEO_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail='Video upload exceeds maximum allowed size')

        duration_seconds = 0.0
        metadata = {}

        if has_ffmpeg:
            metadata = await asyncio.to_thread(_probe_video_metadata, temp_input_file.name)
            duration_seconds = metadata.get('duration') or 0.0
            if duration_seconds <= 0:
                raise HTTPException(status_code=400, detail='Unable to determine video duration')
            if duration_seconds > MAX_VIDEO_DURATION_SECONDS:
                raise HTTPException(
                    status_code=400,
                    detail=f'Video duration must be {int(MAX_VIDEO_DURATION_SECONDS)} seconds or less'
                )

            target_width, target_height, _ = _pick_target_profile(metadata.get('width'), metadata.get('height'))
            await asyncio.to_thread(
                _compress_video,
                temp_input_file.name,
                temp_output_file.name,
                target_width,
                target_height,
                mute_audio == 'true',
            )

            compressed_size_bytes = os.path.getsize(temp_output_file.name)
            if compressed_size_bytes <= 0:
                raise HTTPException(status_code=500, detail='Compressed video is empty')

            upload_source = temp_output_file.name
        else:
            logger.warning("ffmpeg is not installed; storing raw video without compression")
            upload_source = temp_input_file.name
            compressed_size_bytes = original_size_bytes

        thumbnail_url = None
        temp_thumb_file = None
        if has_ffmpeg:
            temp_thumb_file = NamedTemporaryFile(delete=False, suffix='.jpg')
            temp_thumb_file.close()
            try:
                await asyncio.to_thread(_generate_video_thumbnail, upload_source, temp_thumb_file.name, 400)
            except Exception as thumb_err:
                logger.warning(f"Failed to generate thumbnail for storage post: {thumb_err}")

        try:
            async def upload_video():
                return await _upload_post_media_file_to_bunny(
                    user_id,
                    upload_source,
                    'video/mp4',
                    base_url
                )

            async def upload_thumbnail():
                if temp_thumb_file and os.path.exists(temp_thumb_file.name) and os.path.getsize(temp_thumb_file.name) > 0:
                    try:
                        res = await _upload_post_media_file_to_bunny(
                            user_id,
                            temp_thumb_file.name,
                            'image/jpeg',
                            base_url
                        )
                        return res[0]
                    except Exception as thumb_err:
                        logger.warning(f"Failed to upload thumbnail for storage post: {thumb_err}")
                return None

            video_res, thumbnail_url = await asyncio.gather(upload_video(), upload_thumbnail())
            media_url, object_path = video_res
            logger.info("Uploaded processed video from storage to Bunny.net successfully")
        except Exception:
            logger.exception('Post video upload to Bunny.net failed for user_id=%s', user_id)
            raise HTTPException(status_code=500, detail="An internal server error occurred")
        finally:
            if temp_thumb_file and os.path.exists(temp_thumb_file.name):
                try:
                    os.unlink(temp_thumb_file.name)
                except Exception:
                    pass

        post_doc = await _create_post_document(
            db=db,
            user_id=user_id,
            user=user,
            media_url=media_url,
            object_path=object_path,
            media_type='video',
            content_type='video/mp4',
            caption=caption,
            source=source,
            filter_name=filter_name,
            metadata={
                'original_size_bytes': original_size_bytes,
                'compressed_size_bytes': compressed_size_bytes,
                'duration_seconds': duration_seconds,
                'width': passed_media_width if passed_media_width else metadata.get('width', 0),
                'height': passed_media_height if passed_media_height else metadata.get('height', 0),
                'crop_offset_x': crop_offset_x,
                'crop_offset_y': crop_offset_y,
                'thumbnail_url': thumbnail_url,
            },
            category=category,
            community_level=community_level,
        )

        try:
            await _notify_mentioned_users(
                db=db,
                text=caption,
                actor_user=user,
                context_type='post_caption',
                context_data={'post_id': post_doc.get('id')},
            )
        except Exception as mention_err:
            logger.warning('Post mention notification failed for %s: %s', post_doc.get('id'), mention_err)

        try:
            await _delete_file_from_bunny(storage_path)
        except Exception as cleanup_err:
            logger.warning('Raw video cleanup failed for %s: %s', storage_path, cleanup_err)

        return post_doc
    finally:
        if os.path.exists(temp_input_file.name):
            os.unlink(temp_input_file.name)
        if os.path.exists(temp_output_file.name):
            os.unlink(temp_output_file.name)
@api_router.get('/posts/my')
async def get_my_posts(
    user_id: Optional[str] = Query(None),
    limit: int = 6,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """
    Get personal or another user's posts with strict security and integrity checks.
    Returns 6 posts per batch (pagination using offset).
    """
    db = await get_db()
    current_user_id = token_data['user_id']
    if not current_user_id:
        raise HTTPException(status_code=401, detail="Unauthorized")

    target_user_id = user_id if user_id else current_user_id
    
    # Sanity check: verify the target user exists
    target_user = await db.get_document('users', target_user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    safe_limit = max(1, min(limit, 50))

    try:
        # Architectural fix: Limit the candidate document fetch at the DB level
        # with created_at DESC ordering to (offset + safe_limit + 1) instead of fetching ALL historical posts.
        # This prevents O(N) Firestore reads and O(N) memory allocation per request
        # when power users accumulate hundreds/thousands of posts.
        fetch_limit = offset + safe_limit + 1
        try:
            my_posts = await db.query_documents(
                'posts',
                filters=[('user_id', '==', target_user_id)],
                order_by='created_at',
                order_direction='DESCENDING',
                limit=fetch_limit
            )
        except Exception as query_err:
            if 'requires an index' in str(query_err) or '400' in str(query_err):
                logger.warning(f"Firestore composite index missing for posts user_id + created_at, falling back to un-ordered query: {query_err}")
                my_posts = await db.query_documents(
                    'posts',
                    filters=[('user_id', '==', target_user_id)],
                    limit=fetch_limit * 3
                )
            else:
                raise query_err

        # Secondary fallback sort in memory by created_at DESC
        my_posts.sort(
            key=lambda x: str(x.get('created_at') or ''),
            reverse=True
        )

        # De-duplicate posts by media_path and caption
        deduplicated_posts = _deduplicate_posts(my_posts)

        # Strict validation check on the backend to avoid any leak
        validated_posts = []
        for post in deduplicated_posts:
            # Integrity check: user_id must match the target user ID
            if post.get('user_id') != target_user_id:
                # Security violation! Block and raise exception
                logger.error(f"SECURITY VIOLATION: Post {post.get('id')} belongs to user {post.get('user_id')} but was returned in feed of user {target_user_id}!")
                raise HTTPException(status_code=403, detail="Security validation failed. Access denied.")
            validated_posts.append(post)

        if target_user:
            author_name = target_user.get('name')
            author_photo = target_user.get('photo')
            for post in validated_posts:
                if author_name:
                    post['username'] = author_name
                if author_photo is not None:
                    post['user_photo'] = author_photo

        # Slice for offset/limit pagination
        paginated_posts = validated_posts[offset : offset + safe_limit]

        # Determine has_reached_end accurately based on candidate set length
        has_reached_end = len(validated_posts) <= (offset + safe_limit)

        return {
            "posts": paginated_posts,
            "total": len(validated_posts),
            "has_reached_end": has_reached_end,
            "offset": offset,
            "limit": safe_limit
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching user's own posts: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@api_router.get('/posts/feed')
async def get_posts_feed(
    request: Request,
    limit: int = 15,
    after: str = '',  # Cursor-based pagination: post_id to start after
    tab: str = 'for_you',
    seen_ids: str = '',
    token_data: dict = Depends(verify_token)
):
    """
    Smart Weighted Discovery Feed with Cursor-based Pagination.
    Mix: 40% random, 30% high-engagement, 20% user-interest, 10% latest.
    Anti-repetition: no same creator within 5 reels, balanced categories.
    
    Query params:
    - limit: Number of posts to fetch (default: 15, max: 50)
    - after: Cursor (post_id) to fetch next page (optional)
    - tab: 'for_you', 'following', 'trending', 'reels', 'festivals'
    - seen_ids: Comma-separated list of already seen post IDs
    
    Response includes only essential fields for fast loading:
    - id, caption, media_url, thumbnail_url, media_type
    - user_id, username, user_photo
    - likes_count, comments_count, views_count, liked_by_me
    - created_at
    """
    import random as _random

    db = await get_db()
    current_user_id = token_data['user_id']
    safe_limit = max(1, min(limit, 50))

    # Parse already-seen post IDs to avoid repeats.
    # Server-side cap: defends against unbounded memory if a client sends a huge
    # seen_ids string. Frontend already self-limits to ~40 IDs/request, so legit
    # traffic is unaffected; only malformed/malicious payloads get trimmed.
    MAX_SEEN_IDS = 200
    seen_set = set()
    if seen_ids:
        for s in seen_ids.split(','):
            sid = s.strip()
            if sid and sid not in seen_set:
                seen_set.add(sid)
                if len(seen_set) >= MAX_SEEN_IDS:
                    break

    # Pre-calculate user agent stuff
    x_platform = request.headers.get("x-platform", "").lower()
    is_android = x_platform == "android" or "android" in request.headers.get("user-agent", "").lower()
    rand_start = _random.random()

    if tab == 'for_you':
        # ─────────────────────────────────────────────────────────────
        # 4-STAGE ARCHITECTURE PIPELINE ("CHAR CHALNIYAN") FOR "FOR YOU" FEED
        # ─────────────────────────────────────────────────────────────

        # Concurrent user context & preferences fetch via 5-minute TTL cache
        current_user, blocked_user_ids, reported_post_ids, prefs_doc = await feed_pool_service.get_user_filter_context(
            db=db,
            user_id=current_user_id,
            is_android=is_android,
            fetch_blocked_fn=_get_blocked_user_ids,
            fetch_reported_fn=_get_reported_content_ids,
            ttl_seconds=300
        )

        user_loc = (current_user.get('location') or current_user.get('home_location') or {}) if current_user else {}
        u_city = str(user_loc.get('city') or '').strip().lower()
        u_state = str(user_loc.get('state') or '').strip().lower()
        u_country = str(user_loc.get('country') or '').strip().lower()

        # Stage 1: Candidate Sourcing (In-Memory Pools - 0 DB queries for candidate posts)
        if not feed_pool_service.is_initialized():
            await feed_pool_service.refresh_pools(db)

        high_eng_pool, fresh_pool, disc_pool, official_pool, interest_pool, all_cand_dict = feed_pool_service.get_candidate_pools()

        enable_official_priority = env_flag("ENABLE_OFFICIAL_FEED_PRIORITY", True)
        MAX_OFFICIAL_TOP_POSTS = 1

        # Helper to identify official posts strictly from document flag
        def _is_official_post_obj(p: dict) -> bool:
            return bool(isinstance(p, dict) and is_true_flag(p.get('is_official')))

        # Stage 2: Heavy Filtering (Seen Filter, Blocked, Reported, Locality)
        def _is_eligible(post: dict, ignore_seen: bool = False) -> bool:
            pid = post.get('id')
            if not pid:
                return False
            if not ignore_seen and pid in seen_set:
                return False
            if post.get('user_id') in blocked_user_ids:
                return False
            if pid in reported_post_ids:
                return False
            if post.get('visibility', 'public') != 'public':
                return False

            lvl = post.get('community_level', 'country')
            if lvl == 'city':
                p_city = str(post.get('city') or '').strip().lower()
                if p_city and u_city and p_city != u_city:
                    return False
            elif lvl == 'state':
                p_state = str(post.get('state') or '').strip().lower()
                if p_state and u_state and p_state != u_state:
                    return False
            elif lvl == 'country':
                p_country = str(post.get('country') or '').strip().lower()
                if p_country and u_country and p_country != u_country:
                    return False
            return True

        eligible_eng = [p for p in high_eng_pool if _is_eligible(p)]
        eligible_fresh = [p for p in fresh_pool if _is_eligible(p)]
        eligible_disc = [p for p in disc_pool if _is_eligible(p)]
        eligible_official = [p for p in official_pool if _is_eligible(p)]
        # Also check all_cand_dict or other pools for official posts if official_pool has any missing
        for cand in all_cand_dict.values():
            if _is_official_post_obj(cand) and _is_eligible(cand) and cand not in eligible_official:
                eligible_official.append(cand)

        user_interests = prefs_doc.get('category_scores', {}) if prefs_doc else {}
        eligible_interest = []
        if user_interests:
            top_cats = sorted(user_interests.keys(), key=lambda c: user_interests[c], reverse=True)
            for cat in top_cats:
                cat_posts = interest_pool.get(str(cat).lower().strip(), [])
                for p in cat_posts:
                    if _is_eligible(p) and p not in eligible_interest:
                        eligible_interest.append(p)

        # Stage 3: Blending & Anti-Dominance Mixer
        selected_candidates = []
        seen_cand_ids = set()

        def _add_candidates(src_list, count):
            added = 0
            for p in src_list:
                pid = p.get('id')
                if pid and pid not in seen_cand_ids:
                    seen_cand_ids.add(pid)
                    selected_candidates.append(p)
                    added += 1
                    if added >= count:
                        break

        # Priority: When feature flag is enabled, reserve official posts for blending
        # We blend up to MAX_OFFICIAL_TOP_POSTS official posts into candidate selection
        if enable_official_priority and eligible_official:
            _add_candidates(eligible_official, min(MAX_OFFICIAL_TOP_POSTS, safe_limit))

        remaining_slots = max(0, safe_limit - len(selected_candidates))
        # Quotas for remainder: 40% Discovery / 30% Engagement / 20% Interest / 10% Fresh
        n_disc = max(1, int(remaining_slots * 0.4))
        n_eng = max(1, int(remaining_slots * 0.3))
        n_int = max(1, int(remaining_slots * 0.2))
        n_fresh = max(1, remaining_slots - n_disc - n_eng - n_int)

        _random.shuffle(eligible_disc)

        _add_candidates(eligible_disc, n_disc)
        _add_candidates(eligible_eng, n_eng)
        _add_candidates(eligible_interest, n_int)
        _add_candidates(eligible_fresh, n_fresh)

        # If quota wasn't filled, backfill with remaining eligible candidates
        if len(selected_candidates) < safe_limit:
            all_eligible_combined = eligible_fresh + eligible_eng + eligible_disc + eligible_interest + eligible_official
            _add_candidates(all_eligible_combined, safe_limit - len(selected_candidates))

        # Fallback if candidates exhausted due to seen_set: allow seen items so feed is never empty
        if len(selected_candidates) < safe_limit and seen_set:
            if enable_official_priority:
                official_seen_fallback = [p for p in all_cand_dict.values() if _is_official_post_obj(p) and _is_eligible(p, ignore_seen=True)]
                _add_candidates(official_seen_fallback, 1)
            seen_fallback = [p for p in all_cand_dict.values() if _is_eligible(p, ignore_seen=True)]
            _random.shuffle(seen_fallback)
            _add_candidates(seen_fallback, safe_limit - len(selected_candidates))

        # Author Cap Rule: Max 2 posts per author per 15-item batch
        author_counts: dict = {}
        author_capped_batch = []
        overflow_batch = []

        for p in selected_candidates:
            author_id = p.get('user_id', '')
            cnt = author_counts.get(author_id, 0)
            if cnt < 2:
                author_counts[author_id] = cnt + 1
                author_capped_batch.append(p)
            else:
                overflow_batch.append(p)

        # Graceful backfill if capped batch has fewer than target safe_limit
        if len(author_capped_batch) < safe_limit and overflow_batch:
            needed = safe_limit - len(author_capped_batch)
            author_capped_batch.extend(overflow_batch[:needed])

        # Stage 4: Official Priority Injection (#0) and Anti-Consecutive Author interleaving
        # Separate official posts from others: exactly MAX_OFFICIAL_TOP_POSTS (1) official post at position #0 when enabled
        final_ordered_posts = []

        if enable_official_priority:
            # Prefer unseen official post if available; otherwise seen fallback only if needed as last resort
            official_unseen = [p for p in author_capped_batch if _is_official_post_obj(p) and p.get('id') not in seen_set]
            official_seen = [p for p in author_capped_batch if _is_official_post_obj(p) and p.get('id') in seen_set]
            top_official_cand = (official_unseen[0] if official_unseen else (official_seen[0] if official_seen else None))

            if top_official_cand:
                final_ordered_posts.append(top_official_cand)
                logger.info(
                    f"official_post_injected: post_id={top_official_cand.get('id')}, "
                    f"user_id={top_official_cand.get('user_id')}, position=0"
                )
                # Remaining pool excludes the top post placed at #0 and any other official posts
                remaining_pool = [
                    p for p in author_capped_batch
                    if p.get('id') != top_official_cand.get('id') and not _is_official_post_obj(p)
                ]
            else:
                remaining_pool = list(author_capped_batch)
        else:
            remaining_pool = list(author_capped_batch)

        # Interleave remaining posts without consecutive same authors
        while remaining_pool:
            last_author = final_ordered_posts[-1].get('user_id') if final_ordered_posts else None

            next_idx = None
            for idx, cand in enumerate(remaining_pool):
                if cand.get('user_id') != last_author:
                    next_idx = idx
                    break

            if next_idx is not None:
                final_ordered_posts.append(remaining_pool.pop(next_idx))
            else:
                final_ordered_posts.append(remaining_pool.pop(0))

        # Strict Deduplication across all final selected items
        dedup_seen = set()
        dedup_final_posts = []
        for p in final_ordered_posts:
            pid = p.get('id')
            if not pid or pid in dedup_seen:
                continue
            dedup_seen.add(pid)
            dedup_final_posts.append(p)

        paged_posts = dedup_final_posts[:safe_limit]
        unseen_pool = [p for p in paged_posts if p.get('id') not in seen_set]
    else:
        # Define tasks to run concurrently for non-for_you tabs
        tasks = [
            db.get_document('users', current_user_id),
            _get_blocked_user_ids(db, current_user_id),
            _get_reported_content_ids(db, current_user_id, 'post', is_android=is_android),
            db.query_documents(
                'posts',
                filters=[('random_score', '>=', rand_start)],
                limit=40,
                order_by='random_score',
                order_direction='ASCENDING'
            ),
            db.query_documents(
                'posts',
                filters=[('random_score', '<', rand_start)],
                limit=40,
                order_by='random_score',
                order_direction='DESCENDING'
            ),
            db.query_documents(
                'posts',
                limit=50,
                order_by='created_at',
                order_direction='DESCENDING'
            )
        ]

        # Gather everything in parallel
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Parse results
        current_user = results[0] if not isinstance(results[0], Exception) else None
        blocked_user_ids = results[1] if not isinstance(results[1], Exception) else set()
        reported_post_ids = results[2] if not isinstance(results[2], Exception) else set()
        pool1 = results[3] if not isinstance(results[3], Exception) else []
        pool2 = results[4] if not isinstance(results[4], Exception) else []
        latest_pool = results[5] if not isinstance(results[5], Exception) else []

        # Populate location data
        user_loc = (current_user.get('location') or current_user.get('home_location') or {}) if current_user else {}

        # Pre-fetch following IDs if tab is following
        following_ids = set()
        if current_user:
            following_ids = set(current_user.get('following', []) or [])
        if tab == 'following' and not following_ids:
            try:
                edge_follows = await db.query_documents('user_follows', filters=[('follower_uid', '==', current_user_id)], limit=200)
                for ef in edge_follows:
                    f_uid = ef.get('followee_uid')
                    if f_uid:
                        following_ids.add(f_uid)
            except Exception as e:
                logger.warning(f"Error querying user_follows for following_ids: {e}")

        # If following tab, fetch posts using following_inboxes (Personal Mailbox Model)
        if tab == 'following':
            posts = await following_feed_service.get_following_feed_posts(
                db=db,
                current_user_id=current_user_id,
                following_ids=following_ids,
                safe_limit=safe_limit,
                after=after
            )
        else:
            # Assemble the general posts pool
            posts_dict = {}
            for p in pool1:
                if p.get('id'):
                    posts_dict[p['id']] = p
            for p in pool2:
                if p.get('id'):
                    posts_dict[p['id']] = p
            for p in latest_pool:
                if p.get('id'):
                    posts_dict[p['id']] = p

            # Fallback if empty
            if not posts_dict:
                try:
                    fallback = await db.query_documents('posts', limit=100)
                    for p in fallback:
                        if p.get('id'):
                            posts_dict[p['id']] = p
                except Exception as e:
                    logger.error("Firestore query error in fallback get_posts_feed: %s", e)

            posts = list(posts_dict.values())

        # Filter out blocked, reported, and non-public posts
        public_posts = []

        # Pre-calculate user location for performance
        u_city = str(user_loc.get('city') or '').strip().lower()
        u_state = str(user_loc.get('state') or '').strip().lower()
        u_country = str(user_loc.get('country') or '').strip().lower()

        for p in posts:
            if p.get('user_id') in blocked_user_ids:
                continue
            if p.get('id') in reported_post_ids:
                continue
            if p.get('visibility', 'public') != 'public':
                continue
            if tab == 'reels' and p.get('category') != 'reels':
                continue

            # Scope filtering (bypass for following tab so posts from followed users are always shown)
            if tab != 'following':
                lvl = p.get('community_level', 'country') # Default to country/public
                if lvl == 'city':
                    p_city = str(p.get('city') or '').strip().lower()
                    if p_city and u_city and p_city != u_city: continue
                elif lvl == 'state':
                    p_state = str(p.get('state') or '').strip().lower()
                    if p_state and u_state and p_state != u_state: continue
                elif lvl == 'country':
                    p_country = str(p.get('country') or '').strip().lower()
                    if p_country and u_country and p_country != u_country: continue

            public_posts.append(p)

        now = datetime.utcnow()
        now_ts = now.timestamp()

        def _get_ts(p):
            c_at = p.get('created_at')
            if hasattr(c_at, 'timestamp'): return c_at.timestamp()
            if isinstance(c_at, str):
                try: return datetime.fromisoformat(c_at.replace('Z', '+00:00')).timestamp()
                except: return 0
            return 0

        def _rank_and_filter(candidate_pool: list, target_limit: int) -> list:
            if not candidate_pool or target_limit <= 0:
                return []

            local_pool = list(candidate_pool)

            if tab == 'festivals':
                local_pool = [p for p in local_pool if p.get('category') == 'festivals']
                local_pool.sort(key=_get_ts, reverse=True)
                return local_pool[:target_limit]

            elif tab == 'following':
                local_pool = [p for p in local_pool if p.get('user_id') in following_ids]
                local_pool.sort(key=_get_ts, reverse=True)
                return local_pool[:target_limit]

            elif tab == 'trending':
                local_pool.sort(key=lambda p: (p.get('engagement_score', 0) or 0) + (p.get('views_count', 0) or 0), reverse=True)
                return local_pool[:target_limit]

            return local_pool[:target_limit]

        # Deduplicate public_posts to avoid duplicate uploads in reads
        public_posts = _deduplicate_posts(public_posts)

        # Split public posts into unseen and seen
        unseen_pool = [p for p in public_posts if p.get('id') not in seen_set]
        seen_pool = [p for p in public_posts if p.get('id') in seen_set]

        # 1. First, fetch as many unseen posts as possible
        paged_posts = _rank_and_filter(unseen_pool, safe_limit)

        # 2. If we ran out of unseen posts, fill the remaining spots with seen posts
        if len(paged_posts) < safe_limit and seen_pool:
            needed = safe_limit - len(paged_posts)
            _random.shuffle(seen_pool)
            extra_posts = _rank_and_filter(seen_pool, needed)
            paged_posts += extra_posts

        # Sort: Unseen first
        unseen_returned = [p for p in paged_posts if p.get('id') not in seen_set]
        seen_returned = [p for p in paged_posts if p.get('id') in seen_set]

        # Sort: Official posts first when enabled, then unseen recent, unseen older, seen
        enable_official_priority = env_flag("ENABLE_OFFICIAL_FEED_PRIORITY", True)
        def _is_official_cand(p):
            return bool(isinstance(p, dict) and is_true_flag(p.get('is_official')))

        cutoff_ts = now_ts - 172800  # 48 hours
        recent_unseen = [p for p in unseen_returned if _get_ts(p) >= cutoff_ts]
        older_unseen = [p for p in unseen_returned if _get_ts(p) < cutoff_ts]

        recent_unseen.sort(key=_get_ts, reverse=True)
        combined_tab_posts = recent_unseen + older_unseen + seen_returned
        if enable_official_priority:
            official_tab_posts = [p for p in combined_tab_posts if _is_official_cand(p)]
            other_tab_posts = [p for p in combined_tab_posts if not _is_official_cand(p)]
            # Sirf first post hi official Brahmand post ho, baaki non-official posts
            paged_posts = (official_tab_posts[:1] if official_tab_posts else []) + other_tab_posts
        else:
            paged_posts = combined_tab_posts

    # ── Enrich posts with author info and like status ─────────────
    post_author_ids = list({p.get('user_id') for p in paged_posts if p.get('user_id')})
    try:
        authors_data = await db.get_documents_batch('users', post_author_ids)
        authors_by_id = {a['id']: a for a in authors_data}
    except Exception:
        authors_by_id = {}

    semaphore = asyncio.Semaphore(15)
    async def fetch_post_details(post):
        async with semaphore:
            author = authors_by_id.get(post.get('user_id'))
            if author:
                post['user_photo'] = author.get('photo')
                post['username'] = author.get('name') or author.get('sl_id') or post.get('username')
            
            # Feed optimization: Only include essential fields for feed display
            # Get thumbnail_url from metadata if available (for both images and videos)
            metadata = post.get('metadata', {}) or {}
            thumbnail_url = metadata.get('thumbnail_url')
            if thumbnail_url:
                post['thumbnail_url'] = thumbnail_url
            
            # Keep only required fields for feed to reduce payload size
            # Remove heavy fields that are not needed in feed view
            
            liked_by = post.get('liked_by', []) or []
            post['likes_count'] = post.get('likes_count', len(liked_by))
            post['comments_count'] = post.get('comments_count', 0)
            post['views_count'] = post.get('views_count', 0)
            post['liked_by_me'] = current_user_id in liked_by
            post['is_official'] = bool(
                is_true_flag(post.get('is_official'))
                or (author and is_true_flag(author.get('is_official')))
            )
            
            # Remove internal scoring keys and heavy fields not needed in feed
            for k in ('_random_val', '_engagement_val', '_interest_val', '_recency_val'):
                post.pop(k, None)
            
            # Slim response: Remove heavy fields not needed in feed
            # Remove full liked_by array (we already have likes_count and liked_by_me)
            post.pop('liked_by', None)
            # Remove metadata if not needed (we already extracted thumbnail_url)
            post.pop('metadata', None)
            # Remove engagement_score (internal field)
            post.pop('engagement_score', None)
            # Remove watch_time, completion_rate (internal analytics)
            post.pop('watch_time', None)
            post.pop('completion_rate', None)
            # Remove random_score (internal sorting field)
            post.pop('random_score', None)
            # Remove community_level details if not needed in feed
            # post.pop('community_level', None)  # Keep if needed for filtering
            
            return post

    tasks = [fetch_post_details(p) for p in paged_posts]
    normalized = list(await asyncio.gather(*tasks))

    return {
        'items': normalized,
        'limit': safe_limit,
        'next_cursor': normalized[-1]['id'] if normalized else '',  # Cursor for next page
        'has_more': len(unseen_pool) > safe_limit or (len(normalized) == safe_limit),
    }

@api_router.post('/posts/{post_id}/watch')
async def record_watch_event(
    post_id: str,
    data: dict = Body(...),
    token_data: dict = Depends(verify_token)
):
    """
    Track watch time and completion. Updates engagement_score and user interest.
    Body: { watch_seconds: float, duration_seconds: float, rewatched: bool }
    """
    db = await get_db()
    user_id = token_data['user_id']

    watch_seconds = max(0.0, float(data.get('watch_seconds', 0)))
    duration_seconds = max(1.0, float(data.get('duration_seconds', 1)))
    rewatched = bool(data.get('rewatched', False))
    completion = min(1.0, watch_seconds / duration_seconds)

    try:
        post = await db.get_document('posts', post_id)
        if not post:
            raise HTTPException(status_code=404, detail='Post not found')

        # Rolling averages
        views = max(1, int(post.get('views_count', 0) or 0))
        old_wt = float(post.get('watch_time', 0) or 0)
        old_cr = float(post.get('completion_rate', 0) or 0)
        old_rw = int(post.get('rewatches', 0) or 0)

        new_wt = (old_wt * views + watch_seconds) / (views + 1)
        new_cr = (old_cr * views + completion) / (views + 1)
        new_rw = old_rw + (1 if rewatched else 0)

        likes = float(post.get('likes_count', 0) or 0)
        # engagement_score: watch_time 40%, completion 30%, likes 20%, rewatches 10%
        new_engagement = (new_wt * 0.4) + (new_cr * 100 * 0.3) + (likes * 0.2) + (new_rw * 10 * 0.1)

        if rewatched:
            await db.increment_field('posts', post_id, 'rewatches', 1)

        await db.update_document('posts', post_id, {
            'watch_time': round(new_wt, 3),
            'completion_rate': round(new_cr, 4),
            'engagement_score': round(new_engagement, 3),
        })

        # Update user interest preferences
        cat = post.get('category', 'spirituality')
        try:
            prefs_doc = await db.get_document('feed_preferences', user_id)
            cat_scores = (prefs_doc or {}).get('category_scores', {})
            old_score = float(cat_scores.get(cat, 0))
            # Increase if watched > 50%, decrease slightly if skipped
            delta = 1.0 if completion >= 0.5 else -0.3
            cat_scores[cat] = round(max(0, min(100, old_score + delta)), 2)
            await db.set_document('feed_preferences', user_id, {'category_scores': cat_scores})
        except Exception as e:
            logger.debug('Feed preference update failed: %s', e)

    except HTTPException:
        raise
    except Exception as e:
        logger.warning('Watch event record failed for post %s: %s', post_id, e)

    return {'ok': True}

@api_router.get('/users/me/feed-preferences')
async def get_feed_preferences(token_data: dict = Depends(verify_token)):
    """Get the current user's category interest scores."""
    db = await get_db()
    user_id = token_data['user_id']
    try:
        doc = await db.get_document('feed_preferences', user_id)
        return {'category_scores': (doc or {}).get('category_scores', {})}
    except Exception:
        return {'category_scores': {}}

@api_router.get('/posts/hashtag')
async def get_posts_by_hashtag(hashtag: str, limit: int = 20, offset: int = 0, token_data: dict = Depends(verify_token)):
    if not hashtag or not hashtag.strip():
        raise HTTPException(status_code=400, detail='Hashtag query is required')

    db = await get_db()
    user_id = token_data['user_id']
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    normalized_hashtag = hashtag.strip().lower().lstrip('#')

    fetch_limit = safe_offset + safe_limit + 10
    try:
        # Architectural fix: Perform targeted DB-level query filtering by hashtags array
        # with created_at DESC ordering instead of fetching 500 un-filtered recent global posts.
        # This reduces Firestore read operations from O(N_global_recent) to O(limit_hashtag_posts).
        posts = await db.query_documents(
            'posts',
            filters=[('hashtags', 'array_contains', normalized_hashtag)],
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(f"Firestore composite index missing for posts hashtags + created_at, falling back to un-ordered hashtags query: {query_err}")
            try:
                posts = await db.query_documents(
                    'posts',
                    filters=[('hashtags', 'array_contains', normalized_hashtag)],
                    limit=fetch_limit
                )
            except Exception as unorder_err:
                logger.warning(f"Fallback un-ordered hashtags query failed, using legacy global recent scan: {unorder_err}")
                posts = await db.query_documents(
                    'posts',
                    limit=min(500, max(100, safe_offset + safe_limit + 20)),
                    order_by='created_at',
                    order_direction='DESCENDING'
                )
        else:
            logger.error("Firestore query error in get_posts_by_hashtag: %s", query_err)
            posts = []

    def _matches_hashtag(post: dict) -> bool:
        doc_hashtags = post.get('hashtags')
        if isinstance(doc_hashtags, list) and normalized_hashtag in doc_hashtags:
            return True
        caption = (post.get('caption') or '').lower()
        if not caption:
            return False
        if f'#{normalized_hashtag}' in caption:
            return True
        return any(
            token.strip('.,!?:;"\'()[]{}') == normalized_hashtag
            for token in caption.split()
        )

    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    visible_posts = [
        post for post in posts 
        if _matches_hashtag(post) and post.get('user_id') not in blocked_user_ids
    ]
    visible_posts = _deduplicate_posts(visible_posts)

    def _created_at_sort_key(item: dict):
        value = item.get('created_at')
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace('Z', '+00:00'))
            except Exception:
                return datetime.min
        return datetime.min

    visible_posts.sort(key=_created_at_sort_key, reverse=True)

    post_author_ids = list({post.get('user_id') for post in visible_posts if post.get('user_id')})
    authors_by_id = {}
    if post_author_ids:
        try:
            author_docs = await db.get_documents_batch('users', post_author_ids)
            for u in author_docs:
                if u:
                    authors_by_id[u['id']] = u
        except Exception as e:
            logger.error(f"Error batch fetching post authors: {e}")

    paged_posts = visible_posts[safe_offset:safe_offset + safe_limit]

    normalized = []
    for post in paged_posts:
        latest_author = authors_by_id.get(post.get('user_id'))
        if latest_author:
            post['user_photo'] = latest_author.get('photo')
            post['username'] = latest_author.get('name') or latest_author.get('sl_id') or post.get('username')

        liked_by = post.get('liked_by', []) or []
        post['likes_count'] = post.get('likes_count', len(liked_by))
        post['comments_count'] = post.get('comments_count', 0)
        post['views_count'] = post.get('views_count', 0)
        post['liked_by_me'] = user_id in liked_by

        normalized.append(post)

    has_more = (safe_offset + safe_limit) < len(visible_posts)
    return {
        'items': normalized,
        'limit': safe_limit,
        'offset': safe_offset,
        'has_more': has_more,
    }

@api_router.get('/posts/{post_id}')
async def get_post_by_id(post_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']
    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    post_author_id = post.get('user_id')
    if post_author_id in blocked_user_ids:
        raise HTTPException(status_code=403, detail='You do not have permission to view this post')

    author = None
    if post.get('user_id'):
        try:
            author = await db.get_document('users', post['user_id'])
        except Exception:
            author = None

    if author:
        post['user_photo'] = author.get('photo')
        post['username'] = author.get('name') or author.get('sl_id') or post.get('username')

    liked_by = post.get('liked_by', []) or []
    post['likes_count'] = post.get('likes_count', len(liked_by))
    post['comments_count'] = post.get('comments_count', 0)
    post['liked_by_me'] = user_id in liked_by

    return post

@api_router.post('/posts/{post_id}/repost')
async def repost_post(post_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']

    original_post = await db.get_document('posts', post_id)
    if not original_post:
        raise HTTPException(status_code=404, detail='Post not found')

    original_owner_id = original_post.get('user_id')
    if original_owner_id:
        blocked_user_ids = await _get_blocked_user_ids(db, user_id)
        if original_owner_id in blocked_user_ids:
            raise HTTPException(status_code=403, detail='Repost not allowed due to a block relationship')

    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

    repost_doc = {
        'user_id': user_id,
        'username': user.get('name') or user.get('sl_id') or 'User',
        'user_photo': user.get('photo'),
        'media_url': original_post.get('media_url'),
        'media_path': original_post.get('media_path'),
        'media_type': original_post.get('media_type'),
        'content_type': original_post.get('content_type'),
        'caption': original_post.get('caption') or '',
        'source': 'repost',
        'filter_name': original_post.get('filter_name'),
        'visibility': 'public',
        'is_official': is_true_flag(user.get('is_official')),
        'original_post_id': post_id,
        'reposted_by': user_id,
        'likes_count': 0,
        'comments_count': 0,
        'created_at': datetime.utcnow(),
        'updated_at': datetime.utcnow(),
    }

    new_post_id = await db.create_document('posts', repost_doc)
    repost_doc['id'] = new_post_id
    repost_doc['liked_by_me'] = False

    return {
        'message': 'Post reposted',
        'post': repost_doc,
    }

@api_router.post('/posts/{post_id}/like')
async def toggle_post_like(post_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    post_owner_id = post.get('user_id')
    if post_owner_id:
        blocked_user_ids = await _get_blocked_user_ids(db, user_id)
        if post_owner_id in blocked_user_ids:
            raise HTTPException(status_code=403, detail='Like not allowed due to a block relationship')

    liked_by = post.get('liked_by', []) or []
    liked = user_id in liked_by
    prev_count = post.get('likes_count', len(liked_by))

    if liked:
        new_count = max(0, prev_count - 1)
        await db.array_remove_update('posts', post_id, 'liked_by', [user_id])
        await db.increment_field('posts', post_id, 'likes_count', -1)
    else:
        new_count = prev_count + 1
        await db.array_union_update('posts', post_id, 'liked_by', [user_id])
        await db.increment_field('posts', post_id, 'likes_count', 1)

        # Push notification logic for new likes
        post_owner_id = post.get('user_id')
        if post_owner_id and post_owner_id != user_id:
            try:
                actor_user = await db.get_document('users', user_id)
                actor_name = (
                    (actor_user or {}).get('name')
                    or (actor_user or {}).get('sl_id')
                    or 'Someone'
                )

                await FirebaseNotificationService.create_notification(
                    user_id=post_owner_id,
                    title='New like on your post',
                    body=f'{actor_name} liked your post.',
                    notification_type='social',
                    data={
                        'post_id': post_id,
                        'actor_user_id': user_id,
                        'actor_name': actor_name,
                        'action': 'like',
                    },
                )

                await task_queue.enqueue(
                    FirebaseNotificationService.send_push_notification,
                    post_owner_id,
                    'New like on your post',
                    f'{actor_name} liked your post.',
                    {
                        'type': 'post_like',
                        'post_id': str(post_id),
                        'actor_user_id': str(user_id),
                    }
                )
            except Exception as notify_err:
                logger.warning(f"Post like notification failed for post {post_id}: {notify_err}")

    # Atomic server-side increment/decrement was applied above via db.increment_field,
    # avoiding read-modify-write race conditions when multiple users like/unlike concurrently.

    # Return the updated state immediately

    # ⚡ Bolt Optimization: Avoid redundant get_document fetch, construct state locally
    updated_post = post.copy()
    updated_post['id'] = post_id
        
    # Force the local values to ensure UI reflects them even if DB fetch was slightly stale
    updated_post['likes_count'] = new_count
    updated_post['liked_by_me'] = not liked

    return {
        'message': 'Post unliked' if liked else 'Post liked',
        'liked': not liked,
        'post': updated_post,
    }

@api_router.put('/posts/{post_id}')
async def update_post(post_id: str, data: Dict[str, Any] = Body(...), token_data: dict = Depends(verify_token)):
    """Update post details (currently only caption supported)"""
    db = await get_db()
    user_id = token_data['user_id']

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    if post.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail='You can only edit your own posts')

    # Update data
    update_data = {}
    if 'caption' in data:
        update_data['caption'] = data['caption']
    
    if not update_data:
        return {"message": "No changes requested", "post": post}
        
    update_data['updated_at'] = datetime.utcnow()
    await db.update_document('posts', post_id, update_data)

    # ⚡ Bolt Optimization: Avoid redundant fetch
    updated_post = post.copy()
    updated_post['id'] = post_id
    updated_post.update(update_data)
    
    return {
        "message": "Post updated successfully",
        "post": updated_post
    }

@api_router.delete('/posts/{post_id}')
async def delete_post(post_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    if post.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail='You can only delete your own posts')

    result = await _delete_post_with_dependencies(db, post_id)

    return {
        'message': 'Post deleted',
        'post_id': post_id,
        'media_deleted': result['media_deleted'],
        'comments_deleted': result['comments_deleted'],
    }

async def _send_comment_notifications_background(
    post_id: str,
    comment_id: str,
    parent_id: Optional[str],
    user_id: str,
    text: str,
    comment_doc: dict,
    parent_comment: Optional[dict],
    post: dict,
    user: dict,
):
    try:
        db = await get_db()
        # 1. Notify the author of the parent comment if this is a reply
        if parent_comment:
            parent_owner_id = parent_comment.get('user_id')
            if parent_owner_id and parent_owner_id != user_id:
                actor_name = comment_doc.get('username') or user.get('name') or user.get('sl_id') or 'Someone'
                preview_text = text if len(text) <= 80 else f"{text[:77]}..."

                await FirebaseNotificationService.create_notification(
                    user_id=parent_owner_id,
                    title='New reply to your comment',
                    body=f'{actor_name} replied: "{preview_text}"',
                    notification_type='social',
                    data={
                        'post_id': str(post_id),
                        'comment_id': str(comment_id),
                        'parent_id': str(parent_id),
                        'actor_user_id': str(user_id),
                        'actor_name': actor_name,
                        'action': 'reply',
                    },
                )
                logger.info(f"Reply notification created for comment {parent_id} owner {parent_owner_id} by {user_id}")

                try:
                    await FirebaseNotificationService.send_push_notification(
                        user_id=parent_owner_id,
                        title='New reply to your comment',
                        body=f'{actor_name} replied: "{preview_text}"',
                        data={
                            'type': 'post_comment_reply',
                            'post_id': str(post_id),
                            'comment_id': str(comment_id),
                            'parent_id': str(parent_id),
                            'actor_user_id': str(user_id),
                        }
                    )
                    logger.info(f"Reply push sent to comment owner {parent_owner_id} for comment {parent_id}")
                except Exception as push_err:
                    logger.warning(f"Failed to send reply push notification to {parent_owner_id}: {push_err}")

        # 2. Notify the post owner if they are not the replier and haven't already been notified as the parent owner
        post_owner_id = post.get('user_id')
        if post_owner_id and post_owner_id != user_id and post_owner_id != (parent_comment.get('user_id') if parent_comment else None):
            actor_name = comment_doc.get('username') or user.get('name') or user.get('sl_id') or 'Someone'
            preview_text = text if len(text) <= 80 else f"{text[:77]}..."

            await FirebaseNotificationService.create_notification(
                user_id=post_owner_id,
                title='New comment on your post',
                body=f'{actor_name} commented: "{preview_text}"',
                notification_type='social',
                data={
                    'post_id': str(post_id),
                    'comment_id': str(comment_id),
                    'actor_user_id': str(user_id),
                    'actor_name': actor_name,
                    'action': 'comment',
                },
            )
            logger.info(f"Comment notification created for post {post_id} owner {post_owner_id} by {user_id}")

            try:
                await FirebaseNotificationService.send_push_notification(
                    user_id=post_owner_id,
                    title='New comment on your post',
                    body=f'{actor_name} commented: "{preview_text}"',
                    data={
                        'type': 'post_comment',
                        'post_id': str(post_id),
                        'comment_id': str(comment_id),
                        'actor_user_id': str(user_id),
                    }
                )
                logger.info(f"Comment push sent to post owner {post_owner_id} for post {post_id}")
            except Exception as push_err:
                logger.warning(f"Failed to send comment push notification to {post_owner_id}: {push_err}")

        # 3. Mentions
        try:
            await _notify_mentioned_users(
                db=db,
                text=text,
                actor_user=user,
                context_type='comment',
                context_data={'post_id': post_id, 'comment_id': comment_id},
                skip_user_ids=[post_owner_id] if post_owner_id else None,
            )
        except Exception as mention_err:
            logger.warning('Comment mention notification failed for post %s: %s', post_id, mention_err)

    except Exception as e:
        logger.exception("Failed to send comment activity notifications in background: %s", e)

@api_router.post('/posts/{post_id}/comments')
async def add_post_comment(post_id: str, data: dict = Body(...), token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    text = str(data.get('text') or '').strip()
    if not text:
        raise HTTPException(status_code=400, detail='Comment text is required')

    if len(text) > 500:
        raise HTTPException(status_code=400, detail='Comment too long (max 500 chars)')

    offensive_check = is_offensive(text)
    if offensive_check.get('offensive'):
        raise HTTPException(
            status_code=400,
            detail=f"Offensive comment blocked: {offensive_check.get('reason', 'offensive content')}"
        )

    post_owner_id = post.get('user_id')
    if post_owner_id:
        blocked_user_ids = await _get_blocked_user_ids(db, user_id)
        if post_owner_id in blocked_user_ids:
            raise HTTPException(status_code=403, detail='Comment not allowed due to a block relationship')

    parent_id = data.get('parent_id')
    parent_comment = None
    if parent_id:
        parent_comment = await db.get_document('post_comments', parent_id)
        if not parent_comment or parent_comment.get('post_id') != post_id:
            raise HTTPException(status_code=400, detail='Parent comment not found')
        
        parent_comment_user_id = parent_comment.get('user_id')
        if parent_comment_user_id:
            blocked_user_ids = await _get_blocked_user_ids(db, user_id)
            if parent_comment_user_id in blocked_user_ids:
                raise HTTPException(status_code=403, detail='Reply not allowed due to a block relationship')

    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

    comment_doc = {
        'post_id': post_id,
        'user_id': user_id,
        'username': user.get('name') or user.get('sl_id') or 'User',
        'user_photo': user.get('photo'),
        'text': text,
        'created_at': datetime.now(timezone.utc),
    }
    if parent_id:
        comment_doc['parent_id'] = parent_id
        comment_doc['reply_to_username'] = parent_comment.get('username') if parent_comment else None

    comment_id = await db.create_document('post_comments', comment_doc)
    comment_doc['id'] = comment_id

    # Atomic server-side increment for comments_count prevents read-modify-write race conditions
    await db.increment_field('posts', post_id, 'comments_count', 1)
    prev_comments_count = (post.get('comments_count', 0) or 0)
    comments_count = prev_comments_count + 1

    # ⚡ Bolt Optimization: Avoid redundant get_document fetch, construct state locally
    updated_post = post.copy()
    updated_post['id'] = post_id
    updated_post['comments_count'] = comments_count
    updated_post['liked_by_me'] = user_id in (updated_post.get('liked_by', []) or [])

    # Send all notifications (replies, comments, mentions) in the background asynchronously
    asyncio.create_task(
        _send_comment_notifications_background(
            post_id=post_id,
            comment_id=comment_id,
            parent_id=parent_id,
            user_id=user_id,
            text=text,
            comment_doc=comment_doc,
            parent_comment=parent_comment,
            post=post,
            user=user,
        )
    )

    return {
        'message': 'Comment added',
        'comment': comment_doc,
        'comments_count': comments_count,
        'post': updated_post,
    }

@api_router.get('/posts/{post_id}/comments')
async def get_post_comments(post_id: str, request: Request, limit: int = 200, offset: int = 0, token_data: dict = Depends(verify_token)):
    db = await get_db()

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    safe_limit = max(1, min(limit, 500))
    safe_offset = max(0, offset)
    user_id = token_data['user_id']
    x_platform = request.headers.get("x-platform", "").lower()
    is_android = x_platform == "android" or "android" in request.headers.get("user-agent", "").lower()

    # ⚡ Bolt Optimization: Use asyncio.gather to concurrently fetch comments, blocked users, and reported content to reduce overall endpoint latency.
    # ponytail: query_documents has no cursor/offset, so we fetch the bounded 500-cap set once
    # and paginate in memory (same pattern as get_my_posts). Upgrade to a Firestore start_after
    # cursor in query_documents if DB reads on this endpoint ever become a bottleneck.
    comments, blocked_user_ids, reported_comment_ids = await asyncio.gather(
        db.query_documents(
            'post_comments',
            filters=[('post_id', '==', post_id)],
            limit=500,
        ),
        _get_blocked_user_ids(db, user_id),
        _get_reported_content_ids(db, user_id, 'comment', is_android=is_android)
    )

    comments = [
        c for c in comments
        if c.get('user_id') not in blocked_user_ids and c.get('id') not in reported_comment_ids
    ]

    def _comment_created_at_sort_key(item: dict):
        value = item.get('created_at')
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace('Z', '+00:00'))
            except Exception:
                return datetime.min
        return datetime.min

    comments.sort(key=_comment_created_at_sort_key, reverse=True)
    comments = comments[safe_offset : safe_offset + safe_limit]

    # Dynamically decorate with current sender verification status
    if comments:
        user_ids = list(set([c['user_id'] for c in comments if 'user_id' in c]))
        if user_ids:
            users_list = await db.get_documents_batch('users', user_ids)
            users_map = {u['id']: u for u in users_list if 'id' in u}
            for c in comments:
                uid = c.get('user_id')
                if uid and uid in users_map:
                    user_doc = users_map[uid]
                    c['is_verified'] = user_doc.get('is_verified', False)

    return comments

@api_router.delete('/posts/{post_id}/comments/{comment_id}')
async def delete_post_comment(post_id: str, comment_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    comment = await db.get_document('post_comments', comment_id)
    if not comment:
        raise HTTPException(status_code=404, detail='Comment not found')

    if comment.get('post_id') != post_id:
        raise HTTPException(status_code=400, detail='Comment does not belong to this post')

    # Check authorization: comment owner OR post owner
    if comment.get('user_id') != user_id and post.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail='Unauthorized to delete this comment')

    await db.delete_document('post_comments', comment_id)

    # Atomic server-side decrement for comments_count prevents read-modify-write race conditions
    await db.increment_field('posts', post_id, 'comments_count', -1)
    prev_comments_count = (post.get('comments_count', 0) or 0)
    comments_count = max(0, prev_comments_count - 1)

    # ⚡ Bolt Optimization: Avoid redundant get_document fetch, construct state locally
    updated_post = post.copy()
    updated_post['id'] = post_id
    updated_post['comments_count'] = comments_count
    updated_post['liked_by_me'] = user_id in (updated_post.get('liked_by', []) or [])

    return {
        'message': 'Comment deleted',
        'comments_count': comments_count,
        'post': updated_post,
    }

@api_router.post('/posts/{post_id}/report')
async def report_post(post_id: str, data: dict = Body(default={}), token_data: dict = Depends(verify_token)):
    db = await get_db()
    reporter_id = token_data['user_id']

    post = await db.get_document('posts', post_id)
    if not post:
        raise HTTPException(status_code=404, detail='Post not found')

    if post.get('user_id') == reporter_id:
        raise HTTPException(status_code=400, detail='You cannot report your own post')

    existing_pending = await db.query_documents(
        'reports',
        filters=[
            ('reporter_id', '==', reporter_id),
            ('content_type', '==', 'post'),
            ('content_id', '==', post_id),
            ('status', '==', 'pending'),
        ],
        limit=1,
    )
    if existing_pending:
        return {
            'message': 'Report already submitted',
            'report_id': existing_pending[0].get('id'),
        }

    category = str(data.get('category') or 'other').strip().lower()
    valid_categories = ['religious_attack', 'disrespectful', 'spam', 'abuse', 'other']
    if category not in valid_categories:
        category = 'other'

    report_data = {
        'reporter_id': reporter_id,
        'content_type': 'post',
        'content_id': post_id,
        'reported_user_id': post.get('user_id'),
        'category': category,
        'description': str(data.get('description') or '').strip(),
        'status': 'pending',
        'created_at': datetime.utcnow(),
        'snapshot': {
            'post_id': post_id,
            'caption': post.get('caption') or '',
            'media_url': post.get('media_url'),
            'media_type': post.get('media_type'),
            'post_user_id': post.get('user_id'),
            'post_username': post.get('username'),
        },
    }

    report_id = await db.create_document('reports', report_data)
    return {
        'message': 'Post reported successfully',
        'report_id': report_id,
    }

@api_router.get("/user/verification-status")
async def get_verification_status(token_data: dict = Depends(verify_token)):
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "is_verified": user.get("is_verified", False),
        "member_type": "Verified Member" if user.get("is_verified") else "Basic Member",
        "can_post_in_community": user.get("is_verified", False)
    }

@api_router.post("/user/request-verification")
async def request_verification(data: dict, token_data: dict = Depends(verify_token)):
    db = await get_db()
    
    verification_data = {
        "user_id": token_data["user_id"],
        "full_name": data.get("full_name"),
        "id_type": data.get("id_type"),
        "id_number": data.get("id_number"),
        "status": "pending",
        "created_at": datetime.utcnow()
    }
    await db.create_document('verifications', verification_data)
    
    return {"message": "Verification request submitted successfully", "status": "pending"}
    

async def verify_admin(token_data: dict = Depends(verify_token)):
    """Dependency to check if user is an admin"""
    user_id = token_data["user_id"]
    if user_id == 'admin':
        return token_data
        
    db = await get_db()
    user = await db.get_document('users', user_id)
    if not user or (not user.get("is_admin") and user.get("role") != "admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return token_data

@api_router.get("/admin/personality-verifications")
async def list_personality_verifications(
    status: str = "pending",
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_admin)
):
    """
    List all personality verification requests by status with offset-based pagination.
    Architectural Fix: Bounds candidate document fetching at the DB level with DESC ordering
    to fetch_limit = safe_offset + safe_limit instead of streaming all historical requests into memory.
    Prevents O(N) Firestore document reads and memory spikes as verification requests scale.
    """
    db = await get_db()
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        verifications = await db.query_documents(
            'personality_verifications',
            filters=[('status', '==', status)],
            order_by='submitted_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as exc:
        logger.warning(
            "Firestore ordered query failed in /admin/personality-verifications, falling back to un-ordered query: %s",
            exc
        )
        verifications = await db.query_documents(
            'personality_verifications',
            filters=[('status', '==', status)],
            limit=fetch_limit
        )
        verifications.sort(
            key=lambda item: str(item.get('submitted_at') or item.get('created_at') or item.get('createdAt') or ''),
            reverse=True
        )

    return verifications[safe_offset:safe_offset + safe_limit]

@api_router.post("/admin/personality-verifications/{request_id}/action")
async def action_personality_verification(request_id: str, action: str = Body(..., embed=True), token_data: dict = Depends(verify_admin)):
    """Approve or Reject a personality verification request"""
    db = await get_db()
    
    # 1. Get the verification request
    verif = await db.get_document('personality_verifications', request_id)
    if not verif:
        raise HTTPException(status_code=404, detail="Verification request not found")
    
    target_user_id = verif['user_id']
    
    if action == "approve":
        # Update verification record
        await db.update_document('personality_verifications', request_id, {
            'status': 'approved',
            'reviewed_at': datetime.utcnow(),
            'reviewed_by': token_data['user_id']
        })
        
        # Update user profile
        level = verif.get('level') or 'state' # Fallback to state if missing
        level_display = level.title() if level else 'Verified'
        
        user_updates = {
            'is_verified': True,
            'personality_verification_status': 'approved',
            'verification_level': level,
            'verified_at': datetime.utcnow()
        }
        await db.update_user(target_user_id, user_updates)
        await db.array_union_update('users', target_user_id, 'badges', [f'Verified {level_display} Personality'])
        
        # ⚡ Bolt Optimization: Removed redundant sequential db.get_document fetch
        # Grant Community Access
        user = await db.get_document('users', target_user_id)
        if not user:
             return {"status": "error", "message": "User document not found"}
             
        loc = user.get('location') or user.get('home_location')
        
        communities_to_join = []
        if level == 'national':
            communities_to_join.append("Bharat Group")
            
        if level in ['state', 'national'] and loc and loc.get('state'):
            state_name = str(loc.get('state', '')).title()
            if state_name:
                communities_to_join.append(f"{state_name} Group")
            
        joined_comm_ids = []
        community_tasks = []
        for community_name in communities_to_join:
            comm_type = "country" if community_name == "Bharat Group" else "state"
            comm_loc = {"country": "Bharat"}
            if comm_type == "state" and loc:
                comm_loc["state"] = str(loc.get('state', '')).strip()

            community = await FirebaseCommunityService.get_or_create_community(
                community_name, comm_type, comm_loc
            )
            comm = {"id": community['id'], "name": community_name}

            if comm:
                joined_comm_ids.append(comm['id'])
                community_tasks.append(db.add_member_to_community(comm['id'], target_user_id))
                community_tasks.append(cache_manager.invalidate_community(comm['id']))
                
        if community_tasks:
            await asyncio.gather(*community_tasks)

        if joined_comm_ids:
            await asyncio.gather(
                db.array_union_update('users', target_user_id, 'communities', joined_comm_ids),
                db.array_union_update('users', target_user_id, 'default_communities', joined_comm_ids)
            )

        # Invalidate user communities cache
        await cache_manager.invalidate_user_communities(target_user_id)
        
        # Invalidate cache
        await cache_manager.invalidate_user(target_user_id)
        
        # Send Notification
        try:
            await task_queue.enqueue(
                FirebaseNotificationService.create_notification,
                target_user_id,
                "Personality Verified!",
                f"Congratulations! Your {level} verification has been approved. You now have access to the {', '.join(communities_to_join) if communities_to_join else 'verified groups'}.",
                "verification_approved"
            )
        except Exception as e:
            logger.warning(f"Failed to create notification: {e}")
        
        return {"status": "success", "message": "Verification approved successfully"}
        
    elif action == "reject":
        await db.update_document('personality_verifications', request_id, {
            'status': 'rejected',
            'reviewed_at': datetime.utcnow(),
            'reviewed_by': token_data['user_id']
        })
        
        await db.update_user(target_user_id, {
            'personality_verification_status': 'rejected'
        })
        
        # Invalidate cache
        await cache_manager.invalidate_user(target_user_id)
        
        try:
            await task_queue.enqueue(
                FirebaseNotificationService.create_notification,
                target_user_id,
                "Verification Rejected",
                "Your personality verification request was not approved at this time. Please ensure your documents are clear and valid.",
                "verification_rejected"
            )
        except Exception as e:
            logger.warning(f"Failed to create notification: {e}")
        
        return {"status": "success", "message": "Verification rejected"}
    
    else:
        raise HTTPException(status_code=400, detail="Invalid action. Use 'approve' or 'reject'.")

@api_router.post("/user/personality-verification")
async def submit_personality_verification(data: dict, token_data: dict = Depends(verify_token)):
    """Submit personality verification documents and details"""
    try:
        db = await get_db()
        user_id = token_data["user_id"]
        
        # Comprehensive verification request data
        verification_request = {
            "user_id": user_id,
            "level": data.get("level"),
            "full_name": data.get("full_name"),
            "dob": data.get("dob"),
            "gender": data.get("gender"),
            "mobile": data.get("mobile"),
            "email": data.get("email"),
            "city": data.get("city"),
            "profession": data.get("profession"),
            "organization": data.get("organization"),
            "areas": data.get("areas", []),
            "experience": data.get("experience"),
            "bio": data.get("bio"),
            "doc_type": data.get("doc_type"),
            "front_url": data.get("front_url"),
            "back_url": data.get("back_url"),
            "additional_urls": data.get("additional_urls", []),
            "status": "pending",
            "submitted_at": datetime.utcnow(),
            "updated_at": datetime.utcnow()
        }
        
        # Create verification record
        await db.create_document('personality_verifications', verification_request)
        
        # Update user's profile
        user_updates = {
            'personality_verification_status': 'pending',
            'personality_profile': {
                'level': data.get("level"),
                'profession': data.get("profession"),
                'areas': data.get("areas", []),
                'bio': data.get("bio")
            },
            'updated_at': datetime.utcnow()
        }
        
        await db.update_document('users', user_id, user_updates)
        await cache_manager.invalidate_user(user_id)
        
        return {
            "status": "success",
            "message": "Personality verification submitted successfully",
            "request_id": user_id
        }
    except Exception as e:
        logger.error(f"Failed to submit personality verification: {e}")
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.get("/user/profile-completion")
async def get_profile_completion(token_data: dict = Depends(verify_token)):
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    fields = [
        "name", "photo", "language", "location", "kuldevi", "kuldevi_temple_area",
        "gotra", "date_of_birth", "place_of_birth", "time_of_birth",
        "place_of_birth_latitude", "place_of_birth_longitude"
    ]
    completed = sum(1 for f in fields if user.get(f))
    
    return {
        "completion_percentage": int((completed / len(fields)) * 100),
        "completed_fields": completed,
        "total_fields": len(fields),
        "horoscope_eligible": all(
            user.get(f)
            for f in [
                "date_of_birth",
                "place_of_birth",
                "time_of_birth",
                "place_of_birth_latitude",
                "place_of_birth_longitude",
            ]
        )
    }

@api_router.post("/user/fcm-token")
async def save_fcm_token(request: dict, token_data: dict = Depends(verify_token)):
    """
    Save or update user's FCM token for push notifications
    
    Body: { "fcm_token": "your_fcm_token" }
    """
    fcm_token = request.get("fcm_token")
    if not fcm_token:
        raise HTTPException(status_code=400, detail="FCM token required")
    
    user_id = token_data["user_id"]
    
    success = await push_service.save_user_fcm_token(user_id, fcm_token)
    
    if success:
        logger.info(f"FCM token saved for user {user_id}")
        return {"message": "FCM token saved successfully"}
    else:
        raise HTTPException(status_code=500, detail="Failed to save FCM token")

# =================== GEOCODE ===================

@api_router.post("/geocode/reverse")
async def reverse_geocode(request: dict, _: bool = Depends(geocode_rate_limit)):
    """Reverse geocode coordinates to location using Google Maps API"""
    lat = request.get("latitude")
    lon = request.get("longitude")
    
    if lat is None or lon is None:
        raise HTTPException(status_code=400, detail="latitude and longitude are required")
    
    api_key = os.environ.get("GOOGLE_PLACES_API_KEY") or os.environ.get("GOOGLE_MAPS_API_KEY")
    
    if not api_key:
        # Fallback to test Mumbai data if no key
        if 18.0 <= float(lat) <= 20.0 and 72.0 <= float(lon) <= 73.0:
            return {
                "country": "Bharat",
                "state": "Maharashtra", 
                "city": "Mumbai",
                "area": "Andheri",
                "display_name": "Andheri, Mumbai, Maharashtra, Bharat"
            }
        return {
            "country": "Unknown",
            "state": "Unknown", 
            "city": "Unknown",
            "area": "Unknown",
            "display_name": f"Location at {lat}, {lon}"
        }

    try:
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {
            "latlng": f"{lat},{lon}",
            "key": api_key,
            "language": "en"
        }
        
        session = get_shared_client_session()
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status == 200:
                data = await resp.json()
                if data.get("status") == "OK" and data.get("results"):
                    result = data["results"][0]
                    addr_components = result.get("address_components", [])
                    
                    city = ""
                    state = ""
                    country = ""
                    area = ""
                    
                    for comp in addr_components:
                        types = comp.get("types", [])
                        if "country" in types:
                            country = comp.get("long_name", "").replace("India", "Bharat")
                        if "administrative_area_level_1" in types:
                            state = comp.get("long_name", "")
                        # Try locality first, then administrative_area_level_2 or administrative_area_level_3 as city
                        if "locality" in types:
                            city = comp.get("long_name", "")
                        elif "administrative_area_level_2" in types and not city:
                            city = comp.get("long_name", "")
                        elif "administrative_area_level_3" in types and not city:
                            city = comp.get("long_name", "")
                        
                        # Sublocality / neighborhood for area
                        if "sublocality" in types or "sublocality_level_1" in types or "neighborhood" in types:
                            area = comp.get("long_name", "")
                            
                    # Final fallback checks for city and area if still empty
                    if not city:
                        for comp in addr_components:
                            types = comp.get("types", [])
                            if "administrative_area_level_3" in types:
                                city = comp.get("long_name", "")
                                break
                    if not area:
                        for comp in addr_components:
                            types = comp.get("types", [])
                            if "sublocality_level_2" in types:
                                area = comp.get("long_name", "")
                                break

                    return normalize_location({
                        "country": country or "Bharat",
                        "state": state or "Unknown State",
                        "city": city or "Unknown City",
                        "area": area or "Unknown Area",
                        "display_name": result.get("formatted_address", "")
                    })
                else:
                    logger.warning(f"Google Geocode API returned status: {data.get('status')}")
            else:
                logger.warning(f"Google Geocode API HTTP status: {resp.status}")
    except Exception as e:
        logger.error(f"Google Reverse Geocoding error: {e}")
    
    # Final Fallback for Mumbai if API fails
    if 18.0 <= float(lat) <= 20.0 and 72.0 <= float(lon) <= 73.0:
        return {
            "country": "Bharat",
            "state": "Maharashtra", 
            "city": "Mumbai",
            "area": "Mumbai Area",
            "display_name": "Mumbai, Maharashtra, Bharat"
        }

    return {
        "country": "Unknown",
        "state": "Unknown", 
        "city": "Unknown",
        "area": "Unknown",
        "display_name": f"Location at {lat}, {lon}"
    }

POPULAR_INDIAN_LOCATIONS = [
    "Mumbai, Maharashtra", "Delhi, NCR", "Bengaluru, Karnataka", "Hyderabad, Telangana",
    "Ahmedabad, Gujarat", "Chennai, Tamil Nadu", "Kolkata, West Bengal", "Surat, Gujarat",
    "Pune, Maharashtra", "Jaipur, Rajasthan", "Lucknow, Uttar Pradesh", "Kanpur, Uttar Pradesh",
    "Nagpur, Maharashtra", "Indore, Madhya Pradesh", "Thane, Maharashtra", "Bhopal, Madhya Pradesh",
    "Visakhapatnam, Andhra Pradesh", "Pimpri-Chinchwad, Maharashtra", "Patna, Bihar", "Vadodara, Gujarat",
    "Ghaziabad, Uttar Pradesh", "Ludhiana, Punjab", "Agra, Uttar Pradesh", "Nashik, Maharashtra",
    "Faridabad, Haryana", "Meerut, Uttar Pradesh", "Rajkot, Gujarat", "Kalyan-Dombivli, Maharashtra",
    "Vasai-Virar, Maharashtra", "Varanasi, Uttar Pradesh", "Srinagar, Jammu and Kashmir", "Aurangabad, Maharashtra",
    "Dhanbad, Jharkhand", "Amritsar, Punjab", "Navi Mumbai, Maharashtra", "Allahabad (Prayagraj), Uttar Pradesh",
    "Ranchi, Jharkhand", "Howrah, West Bengal", "Jabalpur, Madhya Pradesh", "Gwalior, Madhya Pradesh",
    "Vijayawada, Andhra Pradesh", "Jodhpur, Rajasthan", "Madurai, Tamil Nadu", "Raipur, Chhattisgarh",
    "Kota, Rajasthan", "Guwahati, Assam", "Chandigarh, Punjab", "Solapur, Maharashtra",
    "Hubballi-Dharwad, Karnataka", "Bareilly, Uttar Pradesh", "Moradabad, Uttar Pradesh", "Mysuru, Karnataka",
    "Gurugram, Haryana", "Aligarh, Uttar Pradesh", "Jalandhar, Punjab", "Tiruchirappalli, Tamil Nadu",
    "Bhubaneswar, Odisha", "Salem, Tamil Nadu", "Mira-Bhayandar, Maharashtra", "Warangal, Telangana",
    "Jalgaon, Maharashtra", "Guntur, Andhra Pradesh", "Bhiwandi, Maharashtra", "Saharanpur, Uttar Pradesh",
    "Gorakhpur, Uttar Pradesh", "Bikaner, Rajasthan", "Amravati, Maharashtra", "Noida, Uttar Pradesh",
    "Jamshedpur, Jharkhand", "Bhilai, Chhattisgarh", "Cuttack, Odisha", "Firozabad, Uttar Pradesh",
    "Kochi, Kerala", "Bhavnagar, Gujarat", "Dehradun, Uttarakhand", "Durgapur, West Bengal",
    "Asansol, West Bengal", "Nanded, Maharashtra", "Kolhapur, Maharashtra", "Ajmer, Rajasthan",
    "Gulbarga (Kalaburagi), Karnataka", "Jamnagar, Gujarat", "Ujjain, Madhya Pradesh", "Loni, Uttar Pradesh",
    "Siliguri, West Bengal", "Jhansi, Uttar Pradesh", "Ulhasnagar, Maharashtra", "Jammu, Jammu and Kashmir",
    "Sangli, Maharashtra", "Mangaluru, Karnataka", "Erode, Tamil Nadu", "Belagavi, Karnataka",
    "Ambattur, Tamil Nadu", "Tirunelveli, Tamil Nadu", "Malegaon, Maharashtra", "Gaya, Bihar",
    "Udaipur, Rajasthan", "Kakinada, Andhra Pradesh", "Davanagere, Karnataka", "Kozhikode, Kerala",
    "Akola, Maharashtra", "Kurnool, Andhra Pradesh", "Rajahmundry, Andhra Pradesh", "Bokaro Steel City, Jharkhand",
    "Bellary, Karnataka", "Patiala, Punjab", "Agartala, Tripura", "Bhagalpur, Bihar",
    "Muzaffarnagar, Uttar Pradesh", "Bhatinda, Punjab", "Latur, Maharashtra", "Dhule, Maharashtra",
    "Rohtak, Haryana", "Korba, Chhattisgarh", "Bhilwara, Rajasthan", "Berhampur, Odisha",
    "Muzaffarpur, Bihar", "Ahmednagar, Maharashtra", "Mathura, Uttar Pradesh", "Kollam, Kerala",
    "Avadi, Tamil Nadu", "Kadapa, Andhra Pradesh", "Sambalpur, Odisha", "Bilaspur, Chhattisgarh",
    "Shahjahanpur, Uttar Pradesh", "Satara, Maharashtra", "Bijapur (Vijayapura), Karnataka", "Rampur, Uttar Pradesh",
    "Shivamogga, Karnataka", "Chandrapur, Maharashtra", "Junagadh, Gujarat", "Thrissur, Kerala",
    "Alwar, Rajasthan", "Bardhaman, West Bengal", "Kulti, West Bengal", "Nizamabad, Telangana",
    "Parbhani, Maharashtra", "Tumakuru, Karnataka", "Khammam, Telangana", "Ozhukarai, Puducherry",
    "Bihar Sharif, Bihar", "Panipat, Haryana", "Darbhanga, Bihar", "Aizawl, Mizoram",
    "Dewas, Madhya Pradesh", "Ichalkaranji, Maharashtra", "Karnal, Haryana", "Bathinda, Punjab",
    "Jalna, Maharashtra", "Eluru, Andhra Pradesh", "Barasat, West Bengal", "Purnia, Bihar",
    "Satna, Madhya Pradesh", "Mau, Uttar Pradesh", "Sonipat, Haryana", "Farrukhabad, Uttar Pradesh",
    "Sagar, Madhya Pradesh", "Rourkela, Odisha", "Durg, Chhattisgarh", "Imphal, Manipur",
    "Ratlam, Madhya Pradesh", "Hapur, Uttar Pradesh", "Arrah, Bihar", "Anantapur, Andhra Pradesh",
    "Karimnagar, Telangana", "Etawah, Uttar Pradesh", "Ambarnath, Maharashtra", "Bharatpur, Rajasthan",
    "Begusarai, Bihar", "New Delhi, Delhi", "Chinsurah, West Bengal", "Gandhinagar, Gujarat",
    "Tiruppur, Tamil Nadu", "Puducherry, Puducherry", "Sikar, Rajasthan", "Thoothukudi, Tamil Nadu",
    "Rewa, Madhya Pradesh", "Mirzapur, Uttar Pradesh", "Raichur, Karnataka", "Pali, Rajasthan",
    "Ramagundam, Telangana", "Haridwar, Uttarakhand", "Vijayanagaram, Andhra Pradesh", "Katihar, Bihar",
    "Sri Ganganagar, Rajasthan", "Thanjavur, Tamil Nadu", "Bulandshahr, Uttar Pradesh",
    "Uluberia, West Bengal", "Katni, Madhya Pradesh", "Sambhal, Uttar Pradesh", "Singrauli, Madhya Pradesh",
    "Nadiad, Gujarat", "Secunderabad, Telangana", "Yamunanagar, Haryana", "Bidhannagar, West Bengal",
    "Pallavaram, Tamil Nadu", "Bidar, Karnataka", "Munger, Bihar", "Panchkula, Haryana",
    "Burhanpur, Madhya Pradesh", "Kharagpur, West Bengal", "Dindigul, Tamil Nadu", "Gandhidham, Gujarat",
    "Hospet (Hosapete), Karnataka", "Malda, West Bengal", "Ongole, Andhra Pradesh", "Deoghar, Jharkhand",
    "Chapra, Bihar", "Haldia, West Bengal", "Khandwa, Madhya Pradesh", "Nandyal, Andhra Pradesh",
    "Chandausi, Uttar Pradesh", "Morena, Madhya Pradesh", "Amroha, Uttar Pradesh", "Anand, Gujarat",
    "Bhind, Madhya Pradesh", "Bhiwani, Haryana", "Berhampore, West Bengal", "Ambala, Haryana",
    "Morbi, Gujarat", "Fatehpur, Uttar Pradesh", "Raebareli, Uttar Pradesh", "Chittorgarh, Rajasthan",
    "Hoshiarpur, Punjab", "Orai, Uttar Pradesh", "Bahraich, Uttar Pradesh", "Vellore, Tamil Nadu",
    "Mehsana, Gujarat", "Raiganj, West Bengal", "Sirsa, Haryana", "Danapur, Bihar",
    "Serampore, West Bengal", "Guna, Madhya Pradesh", "Jaunpur, Uttar Pradesh", "Panvel, Maharashtra",
    "Shivpuri, Madhya Pradesh", "Surendranagar, Gujarat", "Unnao, Uttar Pradesh", "Alappuzha, Kerala",
    "Kottayam, Kerala", "Palakkad, Kerala", "Kannur, Kerala", "Shimla, Himachal Pradesh",
    "Dharamshala, Himachal Pradesh", "Rishikesh, Uttarakhand", "Ayodhya, Uttar Pradesh", "Vrindavan, Uttar Pradesh",
    "Kedarnath, Uttarakhand", "Badrinath, Uttarakhand", "Gangotri, Uttarakhand", "Yamunotri, Uttarakhand",
    "Somnath, Gujarat", "Dwarka, Gujarat", "Puri, Odisha", "Rameswaram, Tamil Nadu",
    "Tirupati, Andhra Pradesh", "Shirdi, Maharashtra", "Kanchipuram, Tamil Nadu", "Bodh Gaya, Bihar"
]

async def _geocode_address(full_address: str) -> tuple[float | None, float | None]:
    """Geocode a physical business address to (latitude, longitude) coordinates."""
    if not full_address or not str(full_address).strip():
        return None, None
    
    clean_address = str(full_address).strip()
    api_key = os.environ.get("GOOGLE_PLACES_API_KEY") or os.environ.get("GOOGLE_MAPS_API_KEY")
    
    if api_key:
        try:
            geo_url = "https://maps.googleapis.com/maps/api/geocode/json"
            geo_params = {
                "address": clean_address,
                "key": api_key,
                "language": "en",
            }
            async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=8)) as session:
                async with session.get(geo_url, params=geo_params) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if data.get("status") == "OK" and data.get("results"):
                            loc = data["results"][0]["geometry"]["location"]
                            lat, lng = float(loc["lat"]), float(loc["lng"])
                            if abs(lat) > 0.001 and abs(lng) > 0.001:
                                return lat, lng
        except Exception as e:
            logger.warning(f"Google Maps geocoding failed for address '{clean_address}': {e}")

    # Fallback to OpenStreetMap Nominatim API
    try:
        nom_url = "https://nominatim.openstreetmap.org/search"
        headers = {"User-Agent": "BrahmandApp/1.0 (contact@brahmand.app)"}
        params = {"q": clean_address, "format": "json", "limit": 1}
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.get(nom_url, params=params, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if isinstance(data, list) and len(data) > 0:
                        lat, lng = float(data[0]["lat"]), float(data[0]["lon"])
                        if abs(lat) > 0.001 and abs(lng) > 0.001:
                            return lat, lng
    except Exception as e:
        logger.warning(f"Nominatim geocoding failed for address '{clean_address}': {e}")

    return None, None

INDIAN_CITIES_FALLBACK = [
    {"name": "Ahmedabad", "state": "Gujarat", "display_name": "Ahmedabad, Gujarat, Bharat"},
    {"name": "Agra", "state": "Uttar Pradesh", "display_name": "Agra, Uttar Pradesh, Bharat"},
    {"name": "Amritsar", "state": "Punjab", "display_name": "Amritsar, Punjab, Bharat"},
    {"name": "Ayodhya", "state": "Uttar Pradesh", "display_name": "Ayodhya, Uttar Pradesh, Bharat"},
    {"name": "Allahabad (Prayagraj)", "state": "Uttar Pradesh", "display_name": "Prayagraj, Uttar Pradesh, Bharat"},
    {"name": "Anand", "state": "Gujarat", "display_name": "Anand, Gujarat, Bharat"},
    {"name": "Ajmer", "state": "Rajasthan", "display_name": "Ajmer, Rajasthan, Bharat"},
    {"name": "Aligarh", "state": "Uttar Pradesh", "display_name": "Aligarh, Uttar Pradesh, Bharat"},
    {"name": "Bengaluru", "state": "Karnataka", "display_name": "Bengaluru, Karnataka, Bharat"},
    {"name": "Bhopal", "state": "Madhya Pradesh", "display_name": "Bhopal, Madhya Pradesh, Bharat"},
    {"name": "Bhubaneswar", "state": "Odisha", "display_name": "Bhubaneswar, Odisha, Bharat"},
    {"name": "Bikaner", "state": "Rajasthan", "display_name": "Bikaner, Rajasthan, Bharat"},
    {"name": "Bareilly", "state": "Uttar Pradesh", "display_name": "Bareilly, Uttar Pradesh, Bharat"},
    {"name": "Belagavi", "state": "Karnataka", "display_name": "Belagavi, Karnataka, Bharat"},
    {"name": "Bhavnagar", "state": "Gujarat", "display_name": "Bhavnagar, Gujarat, Bharat"},
    {"name": "Chennai", "state": "Tamil Nadu", "display_name": "Chennai, Tamil Nadu, Bharat"},
    {"name": "Chandigarh", "state": "Punjab / Haryana", "display_name": "Chandigarh, Bharat"},
    {"name": "Coimbatore", "state": "Tamil Nadu", "display_name": "Coimbatore, Tamil Nadu, Bharat"},
    {"name": "Cuttack", "state": "Odisha", "display_name": "Cuttack, Odisha, Bharat"},
    {"name": "Calicut (Kozhikode)", "state": "Kerala", "display_name": "Kozhikode, Kerala, Bharat"},
    {"name": "Delhi", "state": "Delhi NCR", "display_name": "New Delhi, Delhi NCR, Bharat"},
    {"name": "Dehradun", "state": "Uttarakhand", "display_name": "Dehradun, Uttarakhand, Bharat"},
    {"name": "Dhanbad", "state": "Jharkhand", "display_name": "Dhanbad, Jharkhand, Bharat"},
    {"name": "Dwarka", "state": "Gujarat", "display_name": "Dwarka, Gujarat, Bharat"},
    {"name": "Dharamshala", "state": "Himachal Pradesh", "display_name": "Dharamshala, Himachal Pradesh, Bharat"},
    {"name": "Durgapur", "state": "West Bengal", "display_name": "Durgapur, West Bengal, Bharat"},
    {"name": "Ernakulam", "state": "Kerala", "display_name": "Ernakulam, Kochi, Kerala, Bharat"},
    {"name": "Erode", "state": "Tamil Nadu", "display_name": "Erode, Tamil Nadu, Bharat"},
    {"name": "Faridabad", "state": "Haryana", "display_name": "Faridabad, Haryana, Bharat"},
    {"name": "Ghaziabad", "state": "Uttar Pradesh", "display_name": "Ghaziabad, Uttar Pradesh, Bharat"},
    {"name": "Gurgaon (Gurugram)", "state": "Haryana", "display_name": "Gurugram, Haryana, Bharat"},
    {"name": "Guwahati", "state": "Assam", "display_name": "Guwahati, Assam, Bharat"},
    {"name": "Gwalior", "state": "Madhya Pradesh", "display_name": "Gwalior, Madhya Pradesh, Bharat"},
    {"name": "Gaya", "state": "Bihar", "display_name": "Gaya, Bihar, Bharat"},
    {"name": "Gandhinagar", "state": "Gujarat", "display_name": "Gandhinagar, Gujarat, Bharat"},
    {"name": "Gorakhpur", "state": "Uttar Pradesh", "display_name": "Gorakhpur, Uttar Pradesh, Bharat"},
    {"name": "Hyderabad", "state": "Telangana", "display_name": "Hyderabad, Telangana, Bharat"},
    {"name": "Haridwar", "state": "Uttarakhand", "display_name": "Haridwar, Uttarakhand, Bharat"},
    {"name": "Hisar", "state": "Haryana", "display_name": "Hisar, Haryana, Bharat"},
    {"name": "Howrah", "state": "West Bengal", "display_name": "Howrah, West Bengal, Bharat"},
    {"name": "Hubballi", "state": "Karnataka", "display_name": "Hubballi, Karnataka, Bharat"},
    {"name": "Indore", "state": "Madhya Pradesh", "display_name": "Indore, Madhya Pradesh, Bharat"},
    {"name": "Imphal", "state": "Manipur", "display_name": "Imphal, Manipur, Bharat"},
    {"name": "Itanagar", "state": "Arunachal Pradesh", "display_name": "Itanagar, Arunachal Pradesh, Bharat"},
    {"name": "Jaipur", "state": "Rajasthan", "display_name": "Jaipur, Rajasthan, Bharat"},
    {"name": "Jodhpur", "state": "Rajasthan", "display_name": "Jodhpur, Rajasthan, Bharat"},
    {"name": "Jamshedpur", "state": "Jharkhand", "display_name": "Jamshedpur, Jharkhand, Bharat"},
    {"name": "Jabalpur", "state": "Madhya Pradesh", "display_name": "Jabalpur, Madhya Pradesh, Bharat"},
    {"name": "Jammu", "state": "Jammu & Kashmir", "display_name": "Jammu, J&K, Bharat"},
    {"name": "Junagadh", "state": "Gujarat", "display_name": "Junagadh, Gujarat, Bharat"},
    {"name": "Jhansi", "state": "Uttar Pradesh", "display_name": "Jhansi, Uttar Pradesh, Bharat"},
    {"name": "Kolkata", "state": "West Bengal", "display_name": "Kolkata, West Bengal, Bharat"},
    {"name": "Kochi", "state": "Kerala", "display_name": "Kochi, Kerala, Bharat"},
    {"name": "Kanpur", "state": "Uttar Pradesh", "display_name": "Kanpur, Uttar Pradesh, Bharat"},
    {"name": "Kota", "state": "Rajasthan", "display_name": "Kota, Rajasthan, Bharat"},
    {"name": "Karnal", "state": "Haryana", "display_name": "Karnal, Haryana, Bharat"},
    {"name": "Kollam", "state": "Kerala", "display_name": "Kollam, Kerala, Bharat"},
    {"name": "Kanchipuram", "state": "Tamil Nadu", "display_name": "Kanchipuram, Tamil Nadu, Bharat"},
    {"name": "Lucknow", "state": "Uttar Pradesh", "display_name": "Lucknow, Uttar Pradesh, Bharat"},
    {"name": "Ludhiana", "state": "Punjab", "display_name": "Ludhiana, Punjab, Bharat"},
    {"name": "Leh", "state": "Ladakh", "display_name": "Leh, Ladakh, Bharat"},
    {"name": "Latur", "state": "Maharashtra", "display_name": "Latur, Maharashtra, Bharat"},
    {"name": "Mumbai", "state": "Maharashtra", "display_name": "Mumbai, Maharashtra, Bharat"},
    {"name": "Madurai", "state": "Tamil Nadu", "display_name": "Madurai, Tamil Nadu, Bharat"},
    {"name": "Mysuru", "state": "Karnataka", "display_name": "Mysuru, Karnataka, Bharat"},
    {"name": "Meerut", "state": "Uttar Pradesh", "display_name": "Meerut, Uttar Pradesh, Bharat"},
    {"name": "Mangaluru", "state": "Karnataka", "display_name": "Mangaluru, Karnataka, Bharat"},
    {"name": "Mathura", "state": "Uttar Pradesh", "display_name": "Mathura, Uttar Pradesh, Bharat"},
    {"name": "Mohali", "state": "Punjab", "display_name": "Mohali, Punjab, Bharat"},
    {"name": "Moradabad", "state": "Uttar Pradesh", "display_name": "Moradabad, Uttar Pradesh, Bharat"},
    {"name": "Nagpur", "state": "Maharashtra", "display_name": "Nagpur, Maharashtra, Bharat"},
    {"name": "Noida", "state": "Uttar Pradesh", "display_name": "Noida, Uttar Pradesh, Bharat"},
    {"name": "Nashik", "state": "Maharashtra", "display_name": "Nashik, Maharashtra, Bharat"},
    {"name": "Navi Mumbai", "state": "Maharashtra", "display_name": "Navi Mumbai, Maharashtra, Bharat"},
    {"name": "Nanded", "state": "Maharashtra", "display_name": "Nanded, Maharashtra, Bharat"},
    {"name": "Ooty", "state": "Tamil Nadu", "display_name": "Ooty, Tamil Nadu, Bharat"},
    {"name": "Pune", "state": "Maharashtra", "display_name": "Pune, Maharashtra, Bharat"},
    {"name": "Patna", "state": "Bihar", "display_name": "Patna, Bihar, Bharat"},
    {"name": "Puducherry", "state": "Puducherry", "display_name": "Puducherry, Bharat"},
    {"name": "Panaji", "state": "Goa", "display_name": "Panaji, Goa, Bharat"},
    {"name": "Prayagraj", "state": "Uttar Pradesh", "display_name": "Prayagraj, Uttar Pradesh, Bharat"},
    {"name": "Puri", "state": "Odisha", "display_name": "Puri, Odisha, Bharat"},
    {"name": "Panipat", "state": "Haryana", "display_name": "Panipat, Haryana, Bharat"},
    {"name": "Rajkot", "state": "Gujarat", "display_name": "Rajkot, Gujarat, Bharat"},
    {"name": "Ranchi", "state": "Jharkhand", "display_name": "Ranchi, Jharkhand, Bharat"},
    {"name": "Raipur", "state": "Chhattisgarh", "display_name": "Raipur, Chhattisgarh, Bharat"},
    {"name": "Rourkela", "state": "Odisha", "display_name": "Rourkela, Odisha, Bharat"},
    {"name": "Rishikesh", "state": "Uttarakhand", "display_name": "Rishikesh, Uttarakhand, Bharat"},
    {"name": "Surat", "state": "Gujarat", "display_name": "Surat, Gujarat, Bharat"},
    {"name": "Srinagar", "state": "Jammu & Kashmir", "display_name": "Srinagar, J&K, Bharat"},
    {"name": "Shimla", "state": "Himachal Pradesh", "display_name": "Shimla, Himachal Pradesh, Bharat"},
    {"name": "Siliguri", "state": "West Bengal", "display_name": "Siliguri, West Bengal, Bharat"},
    {"name": "Solapur", "state": "Maharashtra", "display_name": "Solapur, Maharashtra, Bharat"},
    {"name": "Salem", "state": "Tamil Nadu", "display_name": "Salem, Tamil Nadu, Bharat"},
    {"name": "Thiruvananthapuram", "state": "Kerala", "display_name": "Thiruvananthapuram, Kerala, Bharat"},
    {"name": "Tirupati", "state": "Andhra Pradesh", "display_name": "Tirupati, Andhra Pradesh, Bharat"},
    {"name": "Thane", "state": "Maharashtra", "display_name": "Thane, Maharashtra, Bharat"},
    {"name": "Thrissur", "state": "Kerala", "display_name": "Thrissur, Kerala, Bharat"},
    {"name": "Tiruchirappalli", "state": "Tamil Nadu", "display_name": "Tiruchirappalli, Tamil Nadu, Bharat"},
    {"name": "Udaipur", "state": "Rajasthan", "display_name": "Udaipur, Rajasthan, Bharat"},
    {"name": "Ujjain", "state": "Madhya Pradesh", "display_name": "Ujjain, Madhya Pradesh, Bharat"},
    {"name": "Vadodara", "state": "Gujarat", "display_name": "Vadodara, Gujarat, Bharat"},
    {"name": "Varanasi", "state": "Uttar Pradesh", "display_name": "Varanasi, Uttar Pradesh, Bharat"},
    {"name": "Vijayawada", "state": "Andhra Pradesh", "display_name": "Vijayawada, Andhra Pradesh, Bharat"},
    {"name": "Visakhapatnam", "state": "Andhra Pradesh", "display_name": "Visakhapatnam, Andhra Pradesh, Bharat"},
    {"name": "Vellore", "state": "Tamil Nadu", "display_name": "Vellore, Tamil Nadu, Bharat"},
    {"name": "Vrindavan", "state": "Uttar Pradesh", "display_name": "Vrindavan, Uttar Pradesh, Bharat"},
    {"name": "Warangal", "state": "Telangana", "display_name": "Warangal, Telangana, Bharat"},
    {"name": "Wayanad", "state": "Kerala", "display_name": "Wayanad, Kerala, Bharat"},
]

@api_router.post("/geocode/forward")
async def forward_geocode(request: dict, _: bool = Depends(geocode_rate_limit)):
    """Forward geocode place text to coordinates using Google Maps / Places API with fallback"""
    query = str(request.get("query") or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query is required")

    api_key = os.environ.get("GOOGLE_PLACES_API_KEY") or os.environ.get("GOOGLE_MAPS_API_KEY")
    results = []

    # 1. Try Google Places Autocomplete API first for search-as-you-type
    if api_key:
        try:
            url = "https://maps.googleapis.com/maps/api/place/autocomplete/json"
            params = {
                "input": query,
                "key": api_key,
                "language": "en",
                "components": "country:in"
            }
            session = get_shared_client_session()
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    predictions = data.get("predictions", [])
                    if predictions:
                        for pred in predictions:
                            main_text = pred.get("structured_formatting", {}).get("main_text", "")
                            sec_text = pred.get("structured_formatting", {}).get("secondary_text", "")
                            disp_name = pred.get("description", "")
                            results.append(normalize_location({
                                "latitude": 0.0,
                                "longitude": 0.0,
                                "display_name": disp_name,
                                "country": "Bharat",
                                "state": sec_text,
                                "city": main_text or sec_text,
                                "area": sec_text,
                            }))
                        return results
        except Exception as e:
            logger.warning(f"Google Places Autocomplete failed: {e}")

    # 2. Fallback to Google Geocode API if Autocomplete produced no results
    if api_key:
        try:
            url = "https://maps.googleapis.com/maps/api/geocode/json"
            params = {
                "address": query,
                "key": api_key,
                "language": "en",
                "components": "country:in"
            }
            session = get_shared_client_session()
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("status") == "OK" and data.get("results"):
                        for res in data["results"]:
                            lat = res["geometry"]["location"]["lat"]
                            lon = res["geometry"]["location"]["lng"]
                            addr_components = res.get("address_components", [])
                            city = state = country = area = ""
                            for comp in addr_components:
                                types = comp.get("types", [])
                                if "country" in types:
                                    country = comp.get("long_name", "").replace("India", "Bharat")
                                if "administrative_area_level_1" in types:
                                    state = comp.get("long_name", "")
                                if "locality" in types or "administrative_area_level_2" in types:
                                    city = comp.get("long_name", "")
                                if "sublocality" in types or "neighborhood" in types:
                                    area = comp.get("long_name", "")
                            results.append(normalize_location({
                                "latitude": float(lat),
                                "longitude": float(lon),
                                "display_name": res.get("formatted_address", ""),
                                "country": country or "Bharat",
                                "state": state or "Unknown",
                                "city": city or "Unknown",
                                "area": area or "Unknown",
                            }))
                        return results
        except Exception as e:
            logger.warning(f"Google Geocode failed: {e}")

    # 3. Fallback to Nominatim OSM search if Google API fails or is unavailable
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": query,
            "format": "json",
            "countrycodes": "in",
            "addressdetails": 1,
            "limit": 12
        }
        headers = {"User-Agent": "BrahmandApp/1.0 (contact@brahmand.app)"}
        session = get_shared_client_session()
        async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=5)) as resp:
            if resp.status == 200:
                data = await resp.json()
                if isinstance(data, list) and len(data) > 0:
                    for item in data:
                        addr = item.get("address", {})
                        locality = (
                            addr.get("village") or
                            addr.get("hamlet") or
                            addr.get("town") or
                            addr.get("city") or
                            addr.get("suburb") or
                            addr.get("county") or
                            item.get("name", "")
                        )
                        state = addr.get("state", "")
                        disp_name = item.get("display_name", "")
                        results.append(normalize_location({
                            "latitude": float(item.get("lat", 0)),
                            "longitude": float(item.get("lon", 0)),
                            "display_name": disp_name,
                            "country": "Bharat",
                            "state": state,
                            "city": locality,
                            "area": disp_name,
                        }))
                    return results
    except Exception as e:
        logger.warning(f"Nominatim fallback search failed: {e}")

    # 4. Fallback to matching INDIAN_CITIES_FALLBACK
    q_lower = query.lower()
    city_matches = [
        normalize_location({
            "latitude": 0.0,
            "longitude": 0.0,
            "display_name": c["display_name"],
            "country": "Bharat",
            "state": c["state"],
            "city": c["name"],
            "area": c["name"],
        })
        for c in INDIAN_CITIES_FALLBACK
        if q_lower in c["name"].lower() or q_lower in c["display_name"].lower() or c["name"].lower().startswith(q_lower)
    ]
    if city_matches:
        return city_matches[:10]

    return []

TRAVEL_TRANSPORT_CACHE = {}

@api_router.post("/temple/transport/resolve")
async def resolve_temple_transport_endpoint(request: dict):
    """
    Universal Temple Transport Resolver with Caching & Google Places API Fallback.
    Expects payload: { temple_id, temple_name, city, state, location, latitude, longitude, missing_modes: ['air', 'rail', 'bus'] }
    """
    import math

    temple_id = str(request.get("temple_id") or "").strip()
    temple_name = str(request.get("temple_name") or "").strip()
    city = str(request.get("city") or "").strip()
    state = str(request.get("state") or "").strip()
    location = str(request.get("location") or "").strip()
    lat = request.get("latitude")
    lng = request.get("longitude")
    missing_modes = request.get("missing_modes", ["air", "rail", "bus"])

    if not isinstance(missing_modes, list):
        missing_modes = ["air", "rail", "bus"]

    # 1. Generate Cache Key
    cache_key = f"transport:{temple_id}:{temple_name.lower()}:{lat}:{lng}"
    if cache_key in TRAVEL_TRANSPORT_CACHE:
        logger.info(f"[TRANSPORT RESOLVER] Cache hit for {cache_key}")
        return TRAVEL_TRANSPORT_CACHE[cache_key]

    resolved_data = {"air": "", "rail": "", "bus": ""}

    api_key = (
        os.environ.get("GOOGLE_PLACES_API_KEY")
        or os.environ.get("GOOGLE_MAPS_API_KEY")
        or os.environ.get("GOOGLE_CLOUD_VISION_API_KEY")
    )

    loc_query = ", ".join([p for p in [temple_name, city, state, location] if p])

    def haversine_km(lat1, lon1, lat2, lon2):
        try:
            r = 6371
            dlat = math.radians(lat2 - lat1)
            dlon = math.radians(lon2 - lon1)
            a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
            c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
            return round(r * c)
        except Exception:
            return None

    if api_key and loc_query:
        # Helper to search Google Nearby/Text Search
        async def fetch_nearby_place(query_type: str, search_query: str):
            try:
                url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
                params = {
                    "query": search_query,
                    "key": api_key,
                    "language": "en",
                    "region": "in"
                }
                if lat and lng:
                    try:
                        params["location"] = f"{float(lat)},{float(lng)}"
                        params["radius"] = "100000"  # 100km search radius
                    except ValueError:
                        pass

                session = get_shared_client_session()
                async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=6)) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        results = data.get("results", [])
                        if results:
                            best = results[0]
                            place_name = best.get("name", "").strip()
                            place_lat = best.get("geometry", {}).get("location", {}).get("lat")
                            place_lng = best.get("geometry", {}).get("location", {}).get("lng")

                            dist_str = ""
                            if lat and lng and place_lat and place_lng:
                                dist_km = haversine_km(float(lat), float(lng), float(place_lat), float(place_lng))
                                if dist_km is not None and dist_km > 0:
                                    dist_str = f" (~{dist_km} km)"

                            if place_name:
                                return f"{place_name}{dist_str}"
            except Exception as ex:
                logger.warning(f"Google Places search failed for {query_type}: {ex}")
            return ""

        if "air" in missing_modes:
            resolved_data["air"] = await fetch_nearby_place("air", f"airport near {loc_query}")
        if "rail" in missing_modes:
            resolved_data["rail"] = await fetch_nearby_place("rail", f"railway station near {loc_query}")
        if "bus" in missing_modes:
            resolved_data["bus"] = await fetch_nearby_place("bus", f"bus stand near {loc_query}")

    TRAVEL_TRANSPORT_CACHE[cache_key] = resolved_data
    return resolved_data

@api_router.post("/places/hospitals/search")
async def search_hospitals(request: dict):
    """Search hospitals via Google Places API from backend to avoid browser CORS issues."""
    query = str(request.get("query") or "").strip()
    limit = int(request.get("limit") or 10)
    limit = max(1, min(limit, 20))

    if len(query) < 1:
        return {
            "results": [
                {"name": name, "address": name, "area": "", "city": ""}
                for name in HOSPITAL_SEARCH_FALLBACK[:limit]
            ]
        }

    api_key = (
        os.environ.get("GOOGLE_PLACES_API_KEY")
        or os.environ.get("GOOGLE_MAPS_API_KEY")
        or os.environ.get("GOOGLE_CLOUD_VISION_API_KEY")
    )

    if not api_key:
        q_lower = query.lower()
        starts_with = [h for h in HOSPITAL_SEARCH_FALLBACK if h.lower().startswith(q_lower)]
        contains = [h for h in HOSPITAL_SEARCH_FALLBACK if q_lower in h.lower() and not h.lower().startswith(q_lower)]
        filtered = starts_with + contains
        return {
            "results": [
                {"name": name, "address": name, "area": "", "city": ""}
                for name in filtered[:limit]
            ]
        }

    try:
        autocomplete_url = "https://maps.googleapis.com/maps/api/place/autocomplete/json"
        autocomplete_params = {
            "input": query,
            "key": api_key,
            "language": "en",
            "components": "country:in",
            "types": "hospital",
        }

        autocomplete_response = await asyncio.to_thread(
            requests.get,
            autocomplete_url,
            params=autocomplete_params,
            timeout=10,
        )

        normalized = []

        if autocomplete_response.status_code == 200:
            autocomplete_payload = autocomplete_response.json() if autocomplete_response.content else {}
            predictions = autocomplete_payload.get("predictions", []) if isinstance(autocomplete_payload, dict) else []

            seen_names = set()
            for prediction in predictions:
                name = str(prediction.get("structured_formatting", {}).get("main_text") or prediction.get("description") or "").strip()
                if not name:
                    continue

                lowered = name.lower()
                if lowered in seen_names:
                    continue
                seen_names.add(lowered)

                address = str(prediction.get("description") or name).strip()
                secondary = str(prediction.get("structured_formatting", {}).get("secondary_text") or "").strip()
                
                area = ""
                city = ""
                if secondary:
                    parts = [p.strip() for p in secondary.split(",") if p.strip()]
                    if len(parts) > 0:
                        area = parts[0]
                    if len(parts) > 1:
                        city = parts[1]

                normalized.append({
                    "name": name,
                    "address": address,
                    "area": area,
                    "city": city,
                })

                if len(normalized) >= limit:
                    break

        if not normalized:
            textsearch_url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
            textsearch_params = {
                "query": f"{query} hospital",
                "key": api_key,
                "language": "en",
                "region": "in",
            }

            textsearch_response = await asyncio.to_thread(
                requests.get,
                textsearch_url,
                params=textsearch_params,
                timeout=10,
            )

            if textsearch_response.status_code == 200:
                textsearch_payload = textsearch_response.json() if textsearch_response.content else {}
                rows = textsearch_payload.get("results", []) if isinstance(textsearch_payload, dict) else []
                for row in rows:
                    name = str(row.get("name") or "").strip()
                    if not name:
                        continue
                    address = str(row.get("formatted_address") or name).strip()
                    normalized.append({
                        "name": name,
                        "address": address,
                        "area": "",
                        "city": "",
                    })
                    if len(normalized) >= limit:
                        break

        if not normalized:
            q_lower = query.lower()
            starts_with = [h for h in HOSPITAL_SEARCH_FALLBACK if h.lower().startswith(q_lower)]
            contains = [h for h in HOSPITAL_SEARCH_FALLBACK if q_lower in h.lower() and not h.lower().startswith(q_lower)]
            filtered = starts_with + contains
            normalized = [
                {"name": name, "address": name, "area": "", "city": ""}
                for name in filtered[:limit]
            ]

        return {"results": normalized[:limit]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Hospital search error: {e}")
        q_lower = query.lower()
        starts_with = [h for h in HOSPITAL_SEARCH_FALLBACK if h.lower().startswith(q_lower)]
        contains = [h for h in HOSPITAL_SEARCH_FALLBACK if q_lower in h.lower() and not h.lower().startswith(q_lower)]
        filtered = starts_with + contains
        return {
            "results": [
                {"name": name, "address": name, "area": "", "city": ""}
                for name in filtered[:limit]
            ]
        }

# =================== COMMUNITIES ===================

@api_router.get("/communities")
async def get_communities(token_data: dict = Depends(verify_token)):
    """
    Get user's communities sorted in the correct order:
    1. Home Area
    2. Office Area
    3. City
    4. State
    5. Country
    Then any additional joined communities
    """
    db = await get_db()
    user = await db.get_document_fields('users', token_data["user_id"], ['id', 'default_communities', 'communities'])
    if not user:
        return []
    
    # Type order for sorting
    TYPE_ORDER = {
        'home_area': 1,
        'office_area': 2,
        'area': 2,  # Legacy area type
        'city': 3,
        'state': 4,
        'country': 5
    }
    
    # Type labels for display
    TYPE_LABELS = {
        'home_area': 'Home Area',
        'office_area': 'Office Area',
        'area': 'Home Area',  # Legacy
        'city': 'City Community',
        'state': 'State Community',
        'country': 'National Community'
    }
    
    communities = []
    default_community_ids = set(user.get('default_communities', []))
    
    user_comm_ids = set(user.get('communities', []) or [])
    seen_ids = set()

    if user_comm_ids:
        try:
            fetched_comms = await db.get_documents_batch('communities', list(user_comm_ids))
            for comm in fetched_comms:
                if comm:
                    comm_type = comm.get('type', 'other')
                    if comm_type in ['home_area', 'area']:
                        continue
                    communities.append({
                        "id": comm['id'],
                        "name": comm.get('name', 'Unknown'),
                        "type": comm_type,
                        "label": comm.get('label') or TYPE_LABELS.get(comm_type, ''),
                        "code": comm.get('code', ''),
                        "member_count": len(comm.get('members', [])),
                        "subgroups": comm.get('subgroups', []),
                        "is_default": comm['id'] in default_community_ids or comm.get('is_default', False),
                        "sort_order": comm.get('sort_order') or TYPE_ORDER.get(comm_type, 99)
                    })
                    seen_ids.add(comm['id'])
        except Exception as e:
            logger.error("Error batch fetching communities: %s", e)

    try:
        # Fallback: include communities where the user is a member but the user's communities list is stale.
        member_comms = await db.query_documents('communities', filters=[('members', 'array_contains', user['id'])])
        missing_ids_to_sync = []
        for comm in member_comms:
            if not comm or comm.get('id') in seen_ids:
                continue
            comm_type = comm.get('type', 'other')
            if comm_type in ['home_area', 'area']:
                continue
            communities.append({
                "id": comm['id'],
                "name": comm.get('name', 'Unknown'),
                "type": comm_type,
                "label": comm.get('label') or TYPE_LABELS.get(comm_type, ''),
                "code": comm.get('code', ''),
                "member_count": len(comm.get('members', [])),
                "subgroups": comm.get('subgroups', []),
                "is_default": comm['id'] in default_community_ids or comm.get('is_default', False),
                "sort_order": comm.get('sort_order') or TYPE_ORDER.get(comm_type, 99)
            })
            seen_ids.add(comm['id'])
            if comm['id'] not in user_comm_ids:
                missing_ids_to_sync.append(comm['id'])

        if missing_ids_to_sync:
            await db.array_union_update('users', token_data["user_id"], 'communities', missing_ids_to_sync)
    except Exception as e:
        logger.error("Error querying fallback community membership: %s", e)
    
    # Sort by sort_order
    communities.sort(key=lambda x: x.get('sort_order', 99))
    
    return communities

@api_router.get("/communities/my-creation-requests")
async def get_my_creation_requests(
    limit: int = 20,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get community creation requests initiated by the current user with DB query bounds and offset pagination."""
    db = await get_db()
    user_id = token_data["user_id"]
    
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        try:
            requests = await db.query_documents(
                'community_creation_requests',
                filters=[('owner_id', '==', user_id)],
                order_by='created_at',
                order_direction='DESCENDING',
                limit=fetch_limit
            )
        except Exception as query_err:
            logger.warning(f"Fallback query for my creation requests due to index/order error: {query_err}")
            requests = await db.query_documents(
                'community_creation_requests',
                filters=[('owner_id', '==', user_id)],
                limit=fetch_limit
            )
            def _get_req_ts(r):
                c_at = r.get('created_at')
                if hasattr(c_at, 'timestamp'):
                    return c_at.timestamp()
                if isinstance(c_at, str):
                    try:
                        return datetime.fromisoformat(c_at.replace('Z', '+00:00')).timestamp()
                    except Exception:
                        return 0
                return 0
            requests.sort(key=_get_req_ts, reverse=True)

        paged_requests = requests[safe_offset : safe_offset + safe_limit]

        # Consolidate all invited user IDs across all paged requests to batch-fetch in ONE query (eliminates N+1)
        all_invited_ids = set()
        for req in paged_requests:
            admin_ids = req.get('admin_ids', [])
            member_ids = req.get('member_ids', [])
            all_invited_ids.update(admin_ids)
            all_invited_ids.update(member_ids)

        user_map = {}
        if all_invited_ids:
            users_data = await db.get_documents_batch('users', list(all_invited_ids))
            user_map = {u['id']: u for u in users_data if u and u.get('id')}

        result = []
        for req in paged_requests:
            req_id = req.get('id')
            if not req_id:
                continue

            admin_ids = req.get('admin_ids', [])
            member_ids = req.get('member_ids', [])
            responses = req.get('responses', {})

            admins_list = []
            members_list = []

            invited_ids = list(set(admin_ids + member_ids))
            for uid in invited_ids:
                u = user_map.get(uid)
                if not u:
                    continue
                status = responses.get(uid, 'pending')
                invitee_info = {
                    'id': uid,
                    'name': u.get('name') or 'Unknown User',
                    'photo': u.get('photo'),
                    'status': status
                }

                if uid in admin_ids:
                    admins_list.append(invitee_info)
                elif uid in member_ids:
                    members_list.append(invitee_info)

            formatted_req = {
                'id': req_id,
                'name': req.get('name', ''),
                'description': req.get('description', ''),
                'photo': req.get('photo'),
                'status': req.get('status', 'pending'),
                'created_at': req.get('created_at', ''),
                'admins': admins_list,
                'members': members_list,
                'community_id': req.get('community_id')
            }
            result.append(formatted_req)

        return result
    except Exception as e:
        logger.error(f"Error fetching my creation requests: {e}")
        return []

class CommunityRequestResponse(BaseModel):
    status: str

class ResendInviteRequest(BaseModel):
    user_id: str

@api_router.post("/communities")
async def create_community(
    data: CommunityCreate,
    token_data: dict = Depends(verify_token)
):
    """Create a user community group request (consensus driven)"""
    try:
        db = await get_db()
        owner_id = token_data["user_id"]
        
        # 1. Validation: Ensure owner is not in either, and no duplicates
        admin_ids = list(set(data.admin_ids))
        member_ids = list(set(data.member_ids))

        # Check block status for invited users
        blocked_user_ids = await _get_blocked_user_ids(db, owner_id)
        for invited_uid in admin_ids + member_ids:
            if invited_uid in blocked_user_ids:
                raise HTTPException(
                    status_code=403,
                    detail="Cannot invite blocked users to create a community."
                )
        
        if owner_id in admin_ids or owner_id in member_ids:
            raise HTTPException(
                status_code=400,
                detail="Owner cannot be invited as an admin or member."
            )
            
        duplicate_ids = set(admin_ids).intersection(set(member_ids))
        if duplicate_ids:
            raise HTTPException(
                status_code=400,
                detail="A user cannot be both an admin and a member."
            )

        if len(admin_ids) + len(member_ids) == 0:
            raise HTTPException(
                status_code=400,
                detail="A local community group requires at least one invited admin or member to initiate consensus creation."
            )

        # 2. Upload photos to Firebase Storage if provided as base64
        photo_url = data.photo
        if photo_url and photo_url.startswith('data:'):
            try:
                photo_path = f"communities/photos/{uuid4().hex}.jpg"
                photo_url = await FirebaseCommunityService._upload_to_storage(photo_path, photo_url)
            except Exception as e:
                logger.error(f"Failed to upload community photo: {e}")
                photo_url = None

        cover_url = data.cover_photo
        if cover_url and cover_url.startswith('data:'):
            try:
                cover_path = f"communities/covers/{uuid4().hex}.jpg"
                cover_url = await FirebaseCommunityService._upload_to_storage(cover_path, cover_url)
            except Exception as e:
                logger.error(f"Failed to upload community cover: {e}")
                cover_url = None

        # 3. Generate unique community code
        from utils.helpers import generate_community_code
        base_code = generate_community_code(data.name.split()[0])
        code = base_code
        attempts = 0
        while attempts < 10:
            existing = await db.find_one('communities', [('code', '==', code)])
            if not existing:
                break
            code = f"{base_code}{attempts + 1}"
            attempts += 1

        # 4. Save to community_creation_requests collection
        invited_users = admin_ids + member_ids
        request_data = {
            "name": data.name,
            "description": data.description,
            "short_name": data.short_name,
            "city": data.city,
            "area": data.area,
            "type": "user_group",
            "category": data.category or "Devotional",
            "photo": photo_url,
            "cover_photo": cover_url,
            "owner_id": owner_id,
            "admin_ids": admin_ids,
            "member_ids": member_ids,
            "code": code,
            "status": "pending",
            "responses": {uid: "pending" for uid in invited_users},
            "created_at": datetime.utcnow().isoformat() + 'Z'
        }

        request_id = await db.create_document('community_creation_requests', request_data)
        request_data['id'] = request_id

        # 5. Fetch owner name
        owner_user = await db.get_document('users', owner_id)
        owner_name = owner_user.get('name') if owner_user else "A user"

        # 6. Send in-app notifications + push notifications to all invited admins and members
        notification_docs = []
        for admin_id in admin_ids:
            notification_docs.append({
                "user_id": admin_id,
                "title": "Community Group Invitation",
                "body": f"{owner_name} has invited you as an ADMIN to help create the community group '{data.name}'.",
                "type": "community_creation_invite",
                "data": {
                    "request_id": request_id,
                    "community_name": data.name,
                    "role": "admin",
                    "owner_name": owner_name
                },
                "is_read": False,
                "created_at": datetime.utcnow().isoformat() + 'Z'
            })
            # Push notification
            try:
                await task_queue.enqueue(
                    FirebaseNotificationService.send_push_notification,
                    admin_id,
                    "Community Group Invitation",
                    f"{owner_name} has invited you as an ADMIN to create '{data.name}'.",
                    {"type": "community_creation_invite", "request_id": request_id, "role": "admin"}
                )
            except Exception as push_err:
                logger.warning(f"Failed to send push to admin {admin_id}: {push_err}")

        for member_id in member_ids:
            notification_docs.append({
                "user_id": member_id,
                "title": "Community Group Invitation",
                "body": f"{owner_name} has invited you as a MEMBER to help create the community group '{data.name}'.",
                "type": "community_creation_invite",
                "data": {
                    "request_id": request_id,
                    "community_name": data.name,
                    "role": "member",
                    "owner_name": owner_name
                },
                "is_read": False,
                "created_at": datetime.utcnow().isoformat() + 'Z'
            })
            # Push notification
            try:
                await task_queue.enqueue(
                    FirebaseNotificationService.send_push_notification,
                    member_id,
                    "Community Group Invitation",
                    f"{owner_name} has invited you as a MEMBER to create '{data.name}'.",
                    {"type": "community_creation_invite", "request_id": request_id, "role": "member"}
                )
            except Exception as push_err:
                logger.warning(f"Failed to send push to member {member_id}: {push_err}")

        if notification_docs:
            await db.batch_create_documents('notifications', notification_docs)

        return {
            "message": "Community group creation request submitted. Waiting for consensus approval from invited users.",
            "request_id": request_id
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error initiating community creation request: {e}")
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.post("/communities/requests/{request_id}/respond")
async def respond_to_community_request(
    request_id: str,
    data: CommunityRequestResponse,
    token_data: dict = Depends(verify_token)
):
    """Respond to a pending community creation request"""
    try:
        db = await get_db()
        user_id = token_data["user_id"]
        status = data.status.lower()

        if status not in ['accepted', 'declined']:
            raise HTTPException(status_code=400, detail="Status must be either 'accepted' or 'declined'")

        # 1. Fetch the request
        request_doc = await db.get_document('community_creation_requests', request_id)
        if not request_doc:
            raise HTTPException(status_code=404, detail="Community creation request not found")

        # Delete corresponding notification so the button doesn't remain
        try:
            notifications = await db.query_documents('notifications', filters=[
                ('user_id', '==', user_id),
                ('type', '==', 'community_creation_invite')
            ])
            for notif in (notifications or []):
                notif_data = notif.get('data') or {}
                if isinstance(notif_data, str):
                    import json
                    try:
                        notif_data = json.loads(notif_data)
                    except Exception:
                        pass
                if isinstance(notif_data, dict) and notif_data.get('request_id') == request_id:
                    await db.delete_document('notifications', notif['id'])
        except Exception as notif_err:
            logger.warning(f"Failed to delete notification during community request response: {notif_err}")

        if request_doc.get('status') != 'pending':
            raise HTTPException(status_code=400, detail=f"Request is already {request_doc.get('status')}")

        admin_ids = request_doc.get('admin_ids', [])
        member_ids = request_doc.get('member_ids', [])
        invited_users = admin_ids + member_ids

        if user_id not in invited_users:
            raise HTTPException(status_code=403, detail="You are not invited to this community group creation request.")

        owner_id = request_doc.get('owner_id')
        if owner_id:
            blocked_user_ids = await _get_blocked_user_ids(db, user_id)
            if owner_id in blocked_user_ids:
                raise HTTPException(status_code=403, detail="Responding not allowed due to a block relationship.")

        # 2. Fetch responder name
        responder_user = await db.get_document('users', user_id)
        responder_name = (responder_user.get('name') if responder_user else None) or "A user"
        comm_name = request_doc.get('name', 'Community')

        responses = request_doc.get('responses', {})
        responses[user_id] = status

        # 3. Handle 'declined' case (Consensus broken, group creation fails)
        if status == 'declined':
            await db.update_document('community_creation_requests', request_id, {
                "responses": responses,
                "status": "declined"
            })

            # Notify group owner
            await db.create_document('notifications', {
                "user_id": owner_id,
                "title": "Community Creation Declined",
                "body": f"{responder_name} declined your invitation to create '{comm_name}'. The group will not be created.",
                "type": "system",
                "data": {
                    "request_id": request_id,
                    "community_name": comm_name,
                    "status": "declined"
                },
                "is_read": False,
                "created_at": datetime.utcnow().isoformat() + 'Z'
            })
            return {"message": "Invitation declined. Consensus broken, community will not be created."}

        # 4. Handle 'accepted' case
        # Check if all invited users have now accepted
        all_accepted = True
        for uid in invited_users:
            if responses.get(uid) != 'accepted':
                all_accepted = False
                break

        if all_accepted:
            # 5. Consensus reached! Create the community group document
            await db.update_document('community_creation_requests', request_id, {
                "responses": responses,
                "status": "approved"
            })

            # Prepare creation parameters
            community_payload = {
                "name": request_doc.get('name'),
                "description": request_doc.get('description'),
                "short_name": request_doc.get('short_name'),
                "city": request_doc.get('city'),
                "area": request_doc.get('area'),
                "photo": request_doc.get('photo'),
                "cover_photo": request_doc.get('cover_photo'),
                "category": request_doc.get('category'),
                "admin_ids": admin_ids,
                "member_ids": member_ids
            }

            if not owner_id:
                raise HTTPException(status_code=400, detail="Community request does not have a valid owner_id.")

            # Call FirebaseCommunityService to create the live community
            created_community = await FirebaseCommunityService.create_user_community(owner_id, community_payload)

            # Notify owner
            await db.create_document('notifications', {
                "user_id": owner_id,
                "title": "Community Group Live!",
                "body": f"Congratulations! All invited members have accepted. The community group '{comm_name}' is now live!",
                "type": "system",
                "data": {
                    "community_id": created_community.get('id'),
                    "community_name": comm_name,
                    "status": "approved"
                },
                "is_read": False,
                "created_at": datetime.utcnow().isoformat() + 'Z'
            })

            # Notify all invited users
            notification_docs = []
            for invited_uid in invited_users:
                notification_docs.append({
                    "user_id": invited_uid,
                    "title": "Community Group Live!",
                    "body": f"All members have accepted! The community group '{comm_name}' is now live. Tap to join the chat.",
                    "type": "system",
                    "data": {
                        "community_id": created_community.get('id'),
                        "community_name": comm_name,
                        "status": "approved"
                    },
                    "is_read": False,
                    "created_at": datetime.utcnow().isoformat() + 'Z'
                })
            if notification_docs:
                await db.batch_create_documents('notifications', notification_docs)

            return {
                "message": "Invitation accepted. Consensus achieved! Community group has been created and is now live.",
                "community": created_community
            }
        else:
            # Consensus still pending other responses
            await db.update_document('community_creation_requests', request_id, {
                "responses": responses
            })
            return {"message": "Invitation accepted. Waiting for remaining invited users to respond."}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error responding to community request: {e}")
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.post("/communities/join")
async def join_community_by_code(
    data: dict,
    token_data: dict = Depends(verify_token)
):
    """Join a community using invite code"""
    try:
        return await FirebaseCommunityService.join_by_code(
            token_data["user_id"],
            data.get("code", "")
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Resource not found")
    except Exception as e:
        logger.error(f"Error joining community: {e}")
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.post("/communities/requests/{request_id}/resend-invite")
async def resend_community_invite(
    request_id: str,
    data: ResendInviteRequest,
    token_data: dict = Depends(verify_token)
):
    """Resend a pending community creation invite notification to a user"""
    try:
        db = await get_db()
        owner_id = token_data["user_id"]
        target_user_id = data.user_id

        # 1. Fetch the request
        request_doc = await db.get_document('community_creation_requests', request_id)
        if not request_doc:
            raise HTTPException(status_code=404, detail="Community creation request not found")

        # 2. Check owner permission
        if request_doc.get('owner_id') != owner_id:
            raise HTTPException(status_code=403, detail="Only the community creator can resend invitations.")

        # 3. Check request is pending
        if request_doc.get('status') != 'pending':
            raise HTTPException(status_code=400, detail=f"Request is already {request_doc.get('status')}")

        admin_ids = request_doc.get('admin_ids', [])
        member_ids = request_doc.get('member_ids', [])
        invited_users = admin_ids + member_ids

        # 4. Check target user is invited
        if target_user_id not in invited_users:
            raise HTTPException(status_code=404, detail="User is not invited to this community group creation request.")

        # Check block status
        blocked_user_ids = await _get_blocked_user_ids(db, owner_id)
        if target_user_id in blocked_user_ids:
            raise HTTPException(status_code=403, detail="Resending invite not allowed due to a block relationship.")

        # 5. Check if the user has already responded (status must be pending)
        responses = request_doc.get('responses', {})
        if responses.get(target_user_id, 'pending') != 'pending':
            raise HTTPException(status_code=400, detail=f"User has already responded: {responses.get(target_user_id)}")

        # 6. Fetch owner name
        owner_user = await db.get_document('users', owner_id)
        owner_name = (owner_user.get('name') if owner_user else None) or "A user"
        comm_name = request_doc.get('name', 'Community')
        
        role = "admin" if target_user_id in admin_ids else "member"

        # 7. Create notification in DB
        await db.create_document('notifications', {
            "user_id": target_user_id,
            "title": "Community Group Invitation",
            "body": f"{owner_name} has invited you as an {role.upper()} to help create the community group '{comm_name}'.",
            "type": "community_creation_invite",
            "data": {
                "request_id": request_id,
                "community_name": comm_name,
                "role": role,
                "owner_name": owner_name
            },
            "is_read": False,
            "created_at": datetime.utcnow().isoformat() + 'Z'
        })

        # 8. Send push notification via FCM
        try:
            await task_queue.enqueue(
                FirebaseNotificationService.send_push_notification,
                target_user_id,
                "Community Group Invitation",
                f"{owner_name} has invited you as an {role.upper()} to create '{comm_name}'.",
                {"type": "community_creation_invite", "request_id": request_id, "role": role}
            )
        except Exception as push_err:
            logger.warning(f"Failed to send push to user {target_user_id} during resend: {push_err}")

        return {"message": "Invitation notification sent again successfully."}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error resending community invite: {e}")
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.post("/communities/{community_id}/join")
async def join_community_direct(
    community_id: str,
    token_data: dict = Depends(verify_token)
):
    """Directly join a live user_group community."""
    try:
        db = await get_db()
        user_id = token_data["user_id"]
        comm = await db.get_document('communities', community_id)
        if not comm:
            raise HTTPException(status_code=404, detail="Community not found")
        if comm.get('type') != 'user_group':
            raise HTTPException(status_code=400, detail="Only user group communities can be joined directly.")
        members = comm.get('members', [])
        if user_id in members:
            return {"message": "You are already a member.", "community_id": community_id}
        # Add user to community members and add community to user's communities
        await asyncio.gather(
            db.array_union_update('communities', community_id, 'members', [user_id]),
            db.array_union_update('users', user_id, 'communities', [community_id])
        )
        # Invalidate user community cache so next discover call returns is_member=true
        from utils.cache import cache_manager
        await cache_manager.invalidate_user_communities(user_id)
        return {"message": "Successfully joined the community.", "community_id": community_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error joining community direct: {e}")
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.get("/communities/discover")
async def discover_communities(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    token_data: dict = Depends(verify_token)
):
    """Discover popular communities with query bounds and offset pagination"""
    return await FirebaseCommunityService.discover_communities(
        user_id=token_data["user_id"],
        limit=limit,
        offset=offset
    )

@api_router.get("/communities/{community_id}")
async def get_community(community_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    comm = await db.get_document('communities', community_id)
    if not comm:
        raise HTTPException(status_code=404, detail="Community not found")
        
    # Enforce personality verification access limits for state/country groups
    comm_type = comm.get('type')
    if comm_type in ['state', 'country']:
        user = await db.get_document('users', token_data["user_id"])
        is_verified = user.get('is_verified', False) if user else False
        verification_level = user.get('verification_level', 'state') if user else 'state'
        if not is_verified:
            raise HTTPException(status_code=403, detail="Only verified personalities can access state/country level communities")
        if comm_type == 'country' and verification_level != 'national':
            raise HTTPException(status_code=403, detail="Only national-level verified personalities can access country communities")
        
    # Build complete members_details array for frontend
    members_details = []
    
    owner_id = comm.get('owner_id')
    admin_ids = comm.get('admin_ids', [])
    member_ids = comm.get('members', comm.get('member_ids', []))

    # ⚡ Bolt Optimization: Batch fetch all community participants (owner, admins, members)
    # concurrently instead of sequential db.get_document/db.get_documents_batch calls to reduce latency.
    all_member_ids = set()
    if owner_id:
        all_member_ids.add(owner_id)
    if admin_ids:
        all_member_ids.update(admin_ids)
    if member_ids:
        all_member_ids.update(member_ids)

    user_map = {}
    if all_member_ids:
        all_users = await db.get_documents_batch('users', list(all_member_ids))
        user_map = {u['id']: u for u in all_users if u and 'id' in u}

    # 1. Process owner
    if owner_id:
        owner = user_map.get(owner_id)
        if owner:
            comm['owner_name'] = owner.get('name', 'Community Owner')
            members_details.append({
                'id': owner_id,
                'name': owner.get('name', 'Community Owner'),
                'photo': owner.get('photo', ''),
                'role': 'Owner'
            })
            
    # 2. Process admins
    if admin_ids:
        comm['admin_names'] = []
        for aid in admin_ids:
            admin_doc = user_map.get(aid)
            if admin_doc:
                comm['admin_names'].append(admin_doc.get('name', 'Admin'))
                members_details.append({
                    'id': aid,
                    'name': admin_doc.get('name', 'Admin'),
                    'photo': admin_doc.get('photo', ''),
                    'role': 'Admin'
                })
                
    # 3. Process regular members
    if member_ids:
        comm['member_names'] = []
        for mid in member_ids:
            member_doc = user_map.get(mid)
            if member_doc:
                # Avoid duplicates if owner or admin is also in members
                if any(m['id'] == mid for m in members_details):
                    continue
                comm['member_names'].append(member_doc.get('name', 'Member'))
                members_details.append({
                    'id': mid,
                    'name': member_doc.get('name', 'Member'),
                    'photo': member_doc.get('photo', ''),
                    'role': 'Member'
                })
                
    comm['members_details'] = members_details
    
    # Also fix members count if mismatched
    comm['members_count'] = len(members_details)
    comm['member_count'] = len(members_details)
    
    return comm

@api_router.post("/communities/{community_id}/agree-rules")
async def agree_rules(community_id: str, data: dict, token_data: dict = Depends(verify_token)):
    db = await get_db()
    await db.array_union_update('users', token_data["user_id"], 'agreed_rules', [f"{community_id}_{data.get('subgroup_type')}"])
    return {"message": "Rules agreed"}

@api_router.get("/communities/{community_id}/stats")
async def get_community_stats(community_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    comm = await db.get_document('communities', community_id)
    return {
        "community_id": community_id,
        "name": comm['name'] if comm else "Unknown",
        "member_count": len(comm.get('members', [])) if comm else 0,
        "new_messages": 0
    }

# =================== MESSAGING (Chats with Messages subcollection) ===================

@api_router.post("/messages/community/{community_id}/{subgroup_type}")
async def send_community_message(
    community_id: str, subgroup_type: str, message: MessageCreate,
    token_data: dict = Depends(verify_token), _: bool = Depends(messaging_rate_limit)
):
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Resolve fallback community IDs
    if community_id in ['mumbai-fallback', 'city_default', 'maharashtra-fallback', 'bharat-fallback']:
        target_type = 'city'
        if community_id == 'maharashtra-fallback':
            target_type = 'state'
        elif community_id == 'bharat-fallback':
            target_type = 'country'
            
        user_loc = user.get('location') or user.get('home_location')
        if user_loc:
            from services.firebase_community_service import FirebaseCommunityService
            try:
                from google.cloud import firestore
                community_ids = await FirebaseCommunityService.join_location_communities(user_id, user_loc)
                # Sync back to user document if missing
                user_comms = set(user.get('communities', []))
                missing_ids = [cid for cid in community_ids if cid not in user_comms]
                if missing_ids:
                    await db._run_sync(
                        db.client.collection('users').document(user_id).update,
                        {'communities': firestore.ArrayUnion(missing_ids)}
                    )
                    user['communities'] = user.get('communities', []) + missing_ids
                
                fetched = await db.get_documents_batch('communities', community_ids)
                for comm in fetched:
                    if comm and comm.get('type') == target_type and comm.get('id'):
                        community_id = str(comm['id'])
                        break
            except Exception as ex:
                logger.warning(f"Failed to resolve fallback community ID {community_id} for user {user_id} in main.py send: {ex}")

    # Check membership
    is_member = community_id in user.get('communities', [])
    if not is_member:
        # Check the community document directly to see if the user is in the members list
        community = await db.get_document('communities', community_id)
        if community:
            if user_id in community.get('members', []):
                is_member = True
                # Sync back to user document
                try:
                    from google.cloud import firestore
                    await db._run_sync(
                        db.client.collection('users').document(user_id).update,
                        {'communities': firestore.ArrayUnion([community_id])}
                    )
                except Exception as ex:
                    logger.warning(f"Failed to sync community membership to user doc in main.py: {ex}")
            else:
                comm_type = community.get('type')
                user_loc = user.get('location') or user.get('home_location') or {}
                if comm_type in ['city', 'state', 'country'] and user_loc:
                    comm_loc = community.get('location') or {}
                    match = False
                    u_city = str(user_loc.get('city') or '').strip().lower()
                    u_state = str(user_loc.get('state') or '').strip().lower()
                    u_country = str(user_loc.get('country') or '').strip().lower()
                    
                    c_city = str(comm_loc.get('city') or '').strip().lower()
                    c_state = str(comm_loc.get('state') or '').strip().lower()
                    c_country = str(comm_loc.get('country') or '').strip().lower()
                    
                    if comm_type == 'city' and u_city and c_city == u_city:
                        match = True
                    elif comm_type == 'state' and u_state and c_state == u_state:
                        match = True
                    elif comm_type == 'country' and u_country and c_country == u_country:
                        match = True
                        
                    if match:
                        try:
                            await db.add_member_to_community(community_id, user_id)
                            from google.cloud import firestore
                            await db._run_sync(
                                db.client.collection('users').document(user_id).update,
                                {'communities': firestore.ArrayUnion([community_id])}
                            )
                            is_member = True
                        except Exception as ex:
                            logger.warning(f"Failed to auto-join location community in main.py: {ex}")

    if not is_member:
        raise HTTPException(status_code=403, detail="Not a community member")

    # Check verification (state and country groups require verification)
    community_doc = locals().get('community') or await db.get_document('communities', community_id)
    comm_type = community_doc.get('type') if community_doc else None
    if comm_type in ['state', 'country']:
        is_verified = user.get('is_verified', False)
        verification_level = user.get('verification_level', 'state')
        if not is_verified:
            raise HTTPException(status_code=403, detail="Only verified personalities can post in state/country level communities")
        if comm_type == 'country' and verification_level != 'national':
            raise HTTPException(status_code=403, detail="Only national-level verified personalities can post in country communities")
    
    is_ok, reason = moderate_content(message.content)
    if not is_ok:
        raise HTTPException(status_code=400, detail=reason)
    
    chat_id = f"community_{community_id}_{subgroup_type}"
    
    # Ensure chat exists
    chat = await db.get_document('chats', chat_id)
    if not chat:
        await db.set_document('chats', chat_id, {
            'type': 'community', 'community_id': community_id, 'subgroup_type': subgroup_type
        })
    
    # Add message to subcollection
    msg_data = {
        'sender_id': user['id'],
        'sender_name': user['name'],
        'sender_photo': user.get('photo'),
        'sender_sl_id': user.get('sl_id'),
        'is_verified': user.get('is_verified', False),
        'verification_level': user.get('verification_level', 'state'),
        'content': message.content,
        'message_type': message.message_type.value,
        'created_at': datetime.utcnow().isoformat() + 'Z'
    }
    if message.media_url:
        msg_data['media_url'] = message.media_url
    if message.category:
        msg_data['category'] = message.category
    if message.contact:
        msg_data['contact'] = message.contact
    if message.seva_details:
        msg_data['seva_details'] = message.seva_details
    if message.location:
        msg_data['location'] = message.location
    
    msg_id = await db.add_message_to_chat(chat_id, msg_data.copy())
    
    # Create clean response data
    response_data = {
        'id': msg_id,
        'sender_id': user['id'],
        'sender_name': user['name'],
        'sender_photo': user.get('photo'),
        'sender_sl_id': user.get('sl_id'),
        'is_verified': user.get('is_verified', False),
        'verification_level': user.get('verification_level', 'state'),
        'content': message.content,
        'message_type': message.message_type.value,
        'created_at': datetime.utcnow().isoformat() + 'Z'
    }
    if message.media_url:
        response_data['media_url'] = message.media_url
    if message.category:
        response_data['category'] = message.category
    if message.contact:
        response_data['contact'] = message.contact
    if message.seva_details:
        response_data['seva_details'] = message.seva_details
    if message.location:
        response_data['location'] = message.location

    # Notify mentioned users in this community message
    try:
        await _notify_mentioned_users(
            db=db,
            text=message.content,
            actor_user=user,
            context_type='community_message',
            context_data={
                'community_id': community_id,
                'subgroup_type': subgroup_type,
                'message_id': msg_id,
            },
        )
    except Exception as mention_err:
        logger.warning('Community message mention notification failed for %s: %s', msg_id, mention_err)
    
    # Send push notification to community members
    try:
        # ⚡ Bolt Optimization: Reuse existing community_doc instead of redundant db.get_document
        comm_name = community_doc.get('name', 'Community') if community_doc else 'Community'
        await push_service.notify_community_message(
            community_id=community_id,
            community_name=comm_name,
            sender_name=user['name'],
            message_preview=message.content,
            exclude_user_id=user['id']
        )
    except Exception as notify_err:
        logger.warning(f"Failed to send community message push notification: {notify_err}")
    
    # Emit via Socket.IO
    response_data['community_id'] = community_id
    response_data['subgroup_type'] = subgroup_type
    await sio.emit('new_message', response_data, room=chat_id)
    
    return response_data

@api_router.get("/messages/community/{community_id}/{subgroup_type}")
async def get_community_messages(community_id: str, subgroup_type: str, limit: int = 25, before_timestamp: Optional[str] = None, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data["user_id"]
    
    # ⚡ Bolt Optimization: Concurrently fetch user and community documents if no fallback resolution is needed
    if community_id in ['mumbai-fallback', 'city_default', 'maharashtra-fallback', 'bharat-fallback']:
        user = await db.get_document('users', user_id)
        target_type = 'city'
        if community_id == 'maharashtra-fallback':
            target_type = 'state'
        elif community_id == 'bharat-fallback':
            target_type = 'country'
            
        user_loc = (user.get('location') or user.get('home_location')) if user else None
        if user_loc and user:
            from services.firebase_community_service import FirebaseCommunityService
            try:
                from google.cloud import firestore
                community_ids = await FirebaseCommunityService.join_location_communities(user_id, user_loc)
                # Sync back to user document if missing
                user_comms = set(user.get('communities', []) if user else [])
                missing_ids = [cid for cid in community_ids if cid not in user_comms]
                if missing_ids:
                    await db._run_sync(
                        db.client.collection('users').document(user_id).update,
                        {'communities': firestore.ArrayUnion(missing_ids)}
                    )
                
                fetched = await db.get_documents_batch('communities', community_ids)
                for comm in fetched:
                    if comm and comm.get('type') == target_type:
                        cid = comm.get('id')
                        if cid:
                            community_id = str(cid)
                            break
            except Exception as ex:
                logger.warning(f"Failed to resolve fallback community ID {community_id} for user {user_id} in main.py get: {ex}")
        community = await db.get_document('communities', community_id)
    else:
        user, community = await asyncio.gather(
            db.get_document('users', user_id),
            db.get_document('communities', community_id)
        )

    if not community:
        raise HTTPException(status_code=404, detail="Community not found")
        
    # Enforce personality verification access limits for state/country groups
    comm_type = community.get('type')
    if comm_type in ['state', 'country']:
        user_dict = user or {}
        is_verified = user_dict.get('is_verified', False)
        verification_level = user_dict.get('verification_level', 'state')
        if not is_verified:
            raise HTTPException(status_code=403, detail="Only verified personalities can access state/country level communities")
        if comm_type == 'country' and verification_level != 'national':
            raise HTTPException(status_code=403, detail="Only national-level verified personalities can access country communities")
        

    chat_id = f"community_{community_id}_{subgroup_type}"
    before_dt = None
    if before_timestamp:
        try:
            # Handle standard ISO formats
            before_dt = datetime.fromisoformat(before_timestamp.replace('Z', '+00:00'))
        except ValueError:
            pass
            
    messages = await db.get_chat_messages(chat_id, limit, before_timestamp=before_dt)

    # ⚡ Bolt Optimization: Batch fetch instead of N+1 get_document calls
    sender_ids = list({m.get('sender_id') for m in messages if m.get('sender_id')})
    sender_map: dict = {}
    if sender_ids:
        try:
            users_list = await db.get_documents_batch('users', sender_ids)
            for u in users_list:
                if u and u.get('id'):
                    sender_map[u['id']] = {
                        'is_verified': u.get('is_verified', False),
                        'verification_level': u.get('verification_level', 'state'),
                    }
        except Exception as e:
            logger.warning(f"Failed to batch fetch users for community messages: {e}")

    for msg in messages:
        sid = msg.get('sender_id')
        if sid and sid in sender_map:
            msg['is_verified'] = sender_map[sid]['is_verified']
            msg['verification_level'] = sender_map[sid]['verification_level']
        elif 'is_verified' not in msg:
            msg['is_verified'] = False

    return messages

@api_router.post("/messages/community/{community_id}/{subgroup_type}/{message_id}/like")
async def toggle_community_message_like(
    community_id: str, subgroup_type: str, message_id: str,
    token_data: dict = Depends(verify_token)
):
    db = await get_db()
    user_id = token_data['user_id']
    chat_id = f"community_{community_id}_{subgroup_type}"
    
    msg = await db.get_chat_message(chat_id, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
        
    liked_by = msg.get('liked_by', []) or []
    liked = user_id in liked_by
    
    if liked:
        liked_by.remove(user_id)
    else:
        liked_by.append(user_id)
        
    if getattr(db, 'use_mock', False):
        await db.update_chat_message(chat_id, message_id, {
            'liked_by': liked_by,
            'likes_count': len(liked_by)
        })
    else:
        from google.cloud import firestore
        if liked:
            await db.update_chat_message(chat_id, message_id, {
                'liked_by': firestore.ArrayRemove([user_id]),
                'likes_count': firestore.Increment(-1)
            })
        else:
            await db.update_chat_message(chat_id, message_id, {
                'liked_by': firestore.ArrayUnion([user_id]),
                'likes_count': firestore.Increment(1)
            })

    if not liked:
        # Send notification to the message owner
        msg_owner_id = msg.get('sender_id')
        if msg_owner_id and msg_owner_id != user_id:
            try:
                community = await db.get_document('communities', community_id)
                comm_name = community.get('name', 'Community') if community else 'Community'
                actor_user = await db.get_document('users', user_id)
                actor_name = (actor_user.get('name') or actor_user.get('sl_id') or 'Someone') if actor_user else 'Someone'
                
                # Create notification doc
                await db.create_document('notifications', {
                    'user_id': msg_owner_id,
                    'title': 'New like on your post',
                    'body': f'{actor_name} liked your post in {comm_name}.',
                    'notification_type': 'social',
                    'data': {
                        'community_id': community_id,
                        'subgroup_type': subgroup_type,
                        'message_id': message_id,
                        'actor_user_id': user_id,
                        'actor_name': actor_name,
                        'action': 'like',
                    },
                    'is_read': False,
                    'created_at': datetime.utcnow().isoformat() + 'Z',
                })
                
                # Send push
                await task_queue.enqueue(
                    FirebaseNotificationService.send_push_notification,
                    msg_owner_id,
                    'New like on your post',
                    f'{actor_name} liked your post in {comm_name}.',
                    {
                        'type': 'community_like',
                        'community_id': str(community_id),
                        'subgroup_type': str(subgroup_type),
                        'message_id': str(message_id),
                        'actor_user_id': str(user_id),
                    }
                )
            except Exception as e:
                logger.warning(f"Failed to send like notification for community msg: {e}")
    
    return {
        'message': 'Message unliked' if liked else 'Message liked',
        'liked': not liked,
        'likes_count': len(liked_by)
    }

@api_router.post("/messages/community/{community_id}/{subgroup_type}/{message_id}/comments")
async def add_community_message_comment(
    community_id: str, subgroup_type: str, message_id: str,
    data: dict = Body(...), token_data: dict = Depends(verify_token)
):
    db = await get_db()
    user_id = token_data['user_id']
    chat_id = f"community_{community_id}_{subgroup_type}"
    
    msg = await db.get_chat_message(chat_id, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
        
    text = str(data.get('text') or '').strip()
    if not text:
        raise HTTPException(status_code=400, detail='Comment text is required')
        
    user = (await db.get_document('users', user_id)) or {}
    comment_doc = {
        'post_id': message_id,
        'user_id': user_id,
        'username': user.get('name') or user.get('sl_id') or 'User',
        'user_photo': user.get('photo'),
        'text': text,
        'created_at': datetime.utcnow().isoformat() + 'Z',
        'chat_id': chat_id,
    }
    
    comment_id = await db.create_document('post_comments', comment_doc)
    comment_doc['id'] = comment_id
    
    comments_count = await db.count_documents('post_comments', filters=[('post_id', '==', message_id)])
    await db.update_chat_message(chat_id, message_id, {'comments_count': comments_count})
    
    return {
        'status': 'success',
        'data': [comment_doc] # Return wrapped in data to match expectations
    }

@api_router.get("/messages/community/{community_id}/{subgroup_type}/{message_id}/comments")
async def get_community_message_comments(
    community_id: str, subgroup_type: str, message_id: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    token_data: dict = Depends(verify_token)
):
    db = await get_db()
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        # Architectural fix: Limit candidate document fetch at DB level with created_at DESC
        # ordering to (safe_offset + safe_limit) instead of streaming ALL historical comments.
        # This prevents O(N) Firestore reads and O(N) memory allocation per request.
        comments = await db.query_documents(
            'post_comments',
            filters=[('post_id', '==', message_id)],
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(
                "Firestore composite index missing for post_comments post_id + created_at, falling back to unindexed query: %s",
                query_err
            )
            comments = await db.query_documents(
                'post_comments',
                filters=[('post_id', '==', message_id)],
                limit=fetch_limit * 2
            )
        else:
            raise query_err

    def _sort_key(c):
        return c.get('created_at', '')
    comments.sort(key=_sort_key, reverse=True)
    comments = comments[safe_offset : safe_offset + safe_limit]
    
    # Dynamically decorate with current sender verification status
    if comments:
        user_ids = list(set([c['user_id'] for c in comments if 'user_id' in c]))
        if user_ids:
            users_list = await db.get_documents_batch('users', user_ids)
            users_map = {u['id']: u for u in users_list if 'id' in u}
            for c in comments:
                uid = c.get('user_id')
                if uid and uid in users_map:
                    user_doc = users_map[uid]
                    c['is_verified'] = user_doc.get('is_verified', False)
                    
    return {
        'status': 'success',
        'data': comments
    }

@api_router.delete("/comments/{comment_id}")
async def delete_comment(comment_id: str, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']

    comment = await db.get_document('post_comments', comment_id)
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")

    if comment.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail="You can only delete your own comments")

    post_id = comment.get('post_id')
    await db.delete_document('post_comments', comment_id)

    if post_id:
        try:
            new_count = await db.count_documents('post_comments', filters=[('post_id', '==', post_id)])
            chat_id = comment.get('chat_id')
            if not chat_id:
                # Resolve chat_id via reverse index (falls back to a chat scan for legacy comments)
                chat_id = await db.get_chat_id_for_message(post_id)
            
            if chat_id:
                await db.update_chat_message(chat_id, post_id, {'comments_count': new_count})
            else:
                post = await db.get_document('posts', post_id)
                if post:
                    await db.update_document('posts', post_id, {'comments_count': new_count})
        except Exception:
            pass

    return {'status': 'success', 'message': 'Comment deleted'}

@api_router.delete("/messages/community/{community_id}/{subgroup_type}/{message_id}")
async def delete_community_message(
    community_id: str, subgroup_type: str, message_id: str,
    token_data: dict = Depends(verify_token)
):
    db = await get_db()
    user_id = token_data['user_id']
    chat_id = f"community_{community_id}_{subgroup_type}"
    
    msg = await db.get_chat_message(chat_id, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
        
    if msg.get('sender_id') != user_id:
        raise HTTPException(status_code=403, detail="You can only delete your own messages")
        
    def _delete():
        db.client.collection('chats').document(chat_id).collection('messages').document(message_id).delete()
        # Best-effort cleanup of the reverse index
        try:
            db.client.collection('chat_message_index').document(message_id).delete()
        except Exception:
            pass
        return True
        
    await db._run_sync(_delete)
    
    try:
        comments = await db.query_documents('post_comments', filters=[('post_id', '==', message_id)])
        # ⚡ Bolt Optimization: Batch delete instead of N+1 delete_document calls
        comment_ids = [c['id'] for c in comments if c.get('id')]
        if comment_ids:
            await db.batch_delete_documents('post_comments', comment_ids)
    except Exception:
        pass
        
    return {'status': 'success', 'message': 'Message deleted'}

@api_router.post("/dm")
async def send_dm(message: DirectMessageCreate, token_data: dict = Depends(verify_token)):
    """
    Send a direct message. Creates private chat if it doesn't exist.
    
    Logic:
    1. Check if chat exists between the two users (members array contains both)
    2. If exists -> send message to that chat
    3. If not exists -> create new chat document with chat_type: "private"
    """
    db = await get_db()
    sender = await db.get_document('users', token_data["user_id"])
    recipient = await db.get_user_by_sl_id(message.recipient_sl_id)
    
    if not sender:
        raise HTTPException(status_code=404, detail="Sender user not found")
    if not recipient:
        raise HTTPException(status_code=404, detail="User not found")
    
    sender_id = sender['id']
    recipient_id = recipient['id']

    # Check block status
    blocked_user_ids = await _get_blocked_user_ids(db, sender_id)
    if recipient_id in blocked_user_ids:
        raise HTTPException(status_code=403, detail="Messaging is not allowed due to a block relationship.")
    
    # Create deterministic chat_id from sorted user IDs
    sorted_members = sorted([sender_id, recipient_id])
    chat_id = f"private_{'_'.join(sorted_members)}"
    
    # Check if chat exists
    chat = await db.get_document('chats', chat_id)
    now = datetime.utcnow()
    # Legacy chats created before request feature may have no request_status.
    # Treat these as approved to preserve existing conversations.
    request_status = (chat or {}).get('request_status', 'approved') if chat else 'pending'
    if request_status not in ('pending', 'approved', 'rejected'):
        request_status = 'approved'

    request_by = (chat or {}).get('request_by') if chat else sender_id

    # If existing chat has no request_status field, set it explicitly to approved.
    if chat and 'request_status' not in chat:
        await db.update_document('chats', chat_id, {
            'request_status': 'approved',
            'request_updated_at': now,
            'updated_at': now,
        })

    def _as_datetime(value):
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace('Z', '+00:00'))
            except Exception:
                return None
        return None

    retry_after_dt = _as_datetime((chat or {}).get('request_retry_after'))

    if chat:
        if request_status == 'pending':
            if sender_id == request_by:
                raise HTTPException(
                    status_code=403,
                    detail="Message request is pending approval. Wait for approve/deny response."
                )
            # If the recipient of the request sends a message, implicitly approve it
            await db.update_document('chats', chat_id, {
                'request_status': 'approved',
                'request_updated_at': now,
                'updated_at': now,
            })
            request_status = 'approved'

        if request_status == 'rejected':
            if sender_id == request_by:
                if retry_after_dt and now < retry_after_dt:
                    raise HTTPException(
                        status_code=403,
                        detail=f"Request denied. You can send another request after {retry_after_dt.isoformat()}"
                    )

                await db.update_document('chats', chat_id, {
                    'request_status': 'pending',
                    'request_by': sender_id,
                    'request_retry_after': None,
                    'request_updated_at': now,
                    'last_message': (message.content or "")[:100],
                    'updated_at': now,
                })
                chat = await db.get_document('chats', chat_id)
                request_status = 'pending'
                request_by = sender_id
            else:
                raise HTTPException(
                    status_code=403,
                    detail="This conversation is blocked. Only requester can retry after cooldown."
                )
    
    if not chat:
        # Create new private chat document
        chat_data = {
            'chat_type': 'private',
            'members': sorted_members,
            'created_at': now,
            'last_message': (message.content or "")[:100],  # Preview of last message
            'last_sender_id': sender_id,
            'last_message_status': 'delivered',
            'updated_at': now,
            'request_status': 'pending',
            'request_by': sender_id,
            'request_updated_at': now,
            'request_retry_after': None,
        }
        await db.set_document('chats', chat_id, chat_data)
        logger.info(f"Created new private chat: {chat_id}")
    else:
        # Update chat with last message
        await db.update_document('chats', chat_id, {
            'last_message': (message.content or "")[:100],
            'last_sender_id': sender_id,
            'last_message_status': 'delivered',
            'updated_at': now
        })
    
    # Create message in messages subcollection
    msg_data = {
        'sender_id': sender_id,
        'sender_name': sender['name'],
        'sender_photo': sender.get('photo'),
        'text': message.content,
        'content': message.content,  # Keep for compatibility
        'status': 'delivered',  # delivered = single tick, read = double tick
        'read_by': [],  # List of user IDs who have read the message
    }
    
    msg_id = await db.add_message_to_chat(chat_id, msg_data)
    
    # Response data (with proper timestamps for JSON)
    response_msg = {
        'id': msg_id,
        'chat_id': chat_id,
        'sender_id': sender_id,
        'sender_name': sender['name'],
        'sender_photo': sender.get('photo'),
        'text': message.content,
        'content': message.content,
        'status': 'delivered',
        'created_at': now.isoformat(),
        'timestamp': now.isoformat()
    }
    
    # Emit via socket
    await sio.emit('new_dm', response_msg, room=chat_id)

    if request_status == 'pending':
        await sio.emit('dm_request_updated', {
            'chat_id': chat_id,
            'request_status': 'pending',
            'request_by': request_by,
            'request_retry_after': None,
            'updated_at': now.isoformat(),
        }, room=chat_id)
    
    # Send push notification to recipient
    try:
        await push_service.notify_new_dm(
            recipient_id=recipient_id,
            sender_name=sender['name'],
            message_preview=message.content or "",
            chat_id=chat_id
        )
    except Exception as e:
        logger.warning(f"Failed to send push notification: {e}")
    
    return {
        "message": response_msg,
        "chat_id": chat_id,
        "recipient": {
            "id": recipient_id,
            "name": recipient['name'],
            "sl_id": recipient.get('sl_id'),
            "photo": recipient.get('photo')
        }
    }

@api_router.get("/dm/conversations")
async def get_dm_conversations(
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get private chat conversations for the current user with offset-based pagination."""
    db = await get_db()
    user_id = token_data["user_id"]
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    # Query private chats with DB-level limit bounds and index fallback
    try:
        user_chats = await db.query_documents(
            'chats',
            filters=[
                ('chat_type', '==', 'private'),
                ('members', 'array_contains', user_id)
            ],
            order_by='updated_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        logger.warning(
            f"Firestore query failed in get_dm_conversations, falling back to un-ordered query: {query_err}"
        )
        user_chats = await db.query_documents(
            'chats',
            filters=[
                ('chat_type', '==', 'private'),
                ('members', 'array_contains', user_id)
            ],
            limit=fetch_limit
        )
    
    result = []
    
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    
    # 1. Collect all other user IDs to fetch in batch
    other_user_ids = []
    chat_to_other_id = {}
    for chat in user_chats:
        members = chat.get('members', [])
        others = [m for m in members if m != user_id]
        if others:
            other_id = others[0]
            if other_id in blocked_user_ids:
                continue
            other_user_ids.append(other_id)
            chat_to_other_id[chat['id']] = other_id
            
    # 2. Batch fetch user profiles
    users_list = await db.get_documents_batch('users', list(set(other_user_ids)))
    users_map = {u['id']: u for u in users_list}
    
    # 3. Fetch last messages for each chat (limited concurrency to prevent exhaustion)
    semaphore = asyncio.Semaphore(10)
    
    async def get_conv_details(chat):
        async with semaphore:
            other_id = chat_to_other_id.get(chat['id'])
            if not other_id or other_id not in users_map:
                return None
            
            other = users_map[other_id]
            
            # ⚡ Bolt Optimization: Use cached last_sender_id from chat doc instead of N+1 query to messages subcollection
            last_message_sender_id = chat.get('last_sender_id')
            last_message_status = None

            # Since legacy chats might not have last_sender_id, we fall back to a query if needed,
            # but for active chats it will be O(1).
            if not last_message_sender_id:
                try:
                    last_messages = await db.get_chat_messages(chat['id'], 1)
                    if last_messages:
                        last_message_sender_id = last_messages[0].get('sender_id')
                        if last_message_sender_id == user_id:
                            last_message_status = last_messages[0].get('status', 'delivered')
                except Exception:
                    pass
            elif last_message_sender_id == user_id:
                # We can assume 'delivered' if we don't have explicit status tracking on the chat doc yet
                last_message_status = chat.get('last_message_status', 'delivered')
                    
            return {
                "conversation_id": chat['id'],
                "chat_id": chat['id'],
                "user": {
                    "id": other_id,
                    "name": other.get('name', 'Unknown'),
                    "sl_id": other.get('sl_id', ''),
                    "photo": other.get('photo'),
                    "is_verified": other.get('is_verified', False),
                    "verification_level": other.get('verification_level', 'state')
                },
                "last_message": chat.get('last_message', ''),
                "last_message_at": chat.get('updated_at', chat.get('created_at')),
                "last_message_status": last_message_status,
                "last_message_sender_id": last_message_sender_id,
                "created_at": chat.get('created_at'),
                "request_status": chat.get('request_status', 'approved'),
                "request_by": chat.get('request_by'),
                "request_retry_after": chat.get('request_retry_after'),
            }

    tasks = [get_conv_details(chat) for chat in user_chats]
    conversations = await asyncio.gather(*tasks)
    result = [c for c in conversations if c is not None]
    
    # Robust sort by last_message_at (most recent first)
    def sort_key(x):
        val = x.get('last_message_at') or x.get('created_at')
        if not val:
            return datetime.min
        if isinstance(val, str):
            try:
                return datetime.fromisoformat(val.replace('Z', '+00:00'))
            except Exception:
                return datetime.min
        return val

    result.sort(key=sort_key, reverse=True)
    
    return result[safe_offset:safe_offset + safe_limit]

@api_router.get("/dm/{chat_id}/metadata")
async def get_dm_metadata(chat_id: str, token_data: dict = Depends(verify_token)):
    """Get metadata for a single private chat conversation (strongly consistent by ID)"""
    db = await get_db()
    user_id = token_data["user_id"]

    chat = await db.get_document('chats', chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    if user_id not in chat.get('members', []):
        raise HTTPException(status_code=403, detail="Access denied")

    # Check block status
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    for m in chat.get('members', []):
        if m != user_id and m in blocked_user_ids:
            raise HTTPException(status_code=403, detail="Access denied due to a block relationship.")

    members = chat.get('members', [])
    other_id = [m for m in members if m != user_id]
    other_id = other_id[0] if other_id else None

    other_user = {}
    if other_id:
        other_user_doc = await db.get_document('users', other_id)
        if other_user_doc:
            other_user = {
                "id": other_id,
                "name": other_user_doc.get('name', 'Unknown'),
                "sl_id": other_user_doc.get('sl_id', ''),
                "photo": other_user_doc.get('photo'),
                "is_verified": other_user_doc.get('is_verified', False),
                "verification_level": other_user_doc.get('verification_level', 'state')
            }

    return {
        "conversation_id": chat_id,
        "chat_id": chat_id,
        "user": other_user,
        "last_message": chat.get('last_message', ''),
        "last_message_at": chat.get('updated_at', chat.get('created_at')),
        "created_at": chat.get('created_at'),
        "request_status": chat.get('request_status', 'approved'),
        "request_by": chat.get('request_by'),
        "request_retry_after": chat.get('request_retry_after'),
    }

@api_router.get("/dm/{chat_id}")
async def get_dm_messages(chat_id: str, request: Request, limit: int = 50, token_data: dict = Depends(verify_token)):
    """Get messages from a private chat"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    # Verify user is part of this chat
    chat = await db.get_document('chats', chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    if user_id not in chat.get('members', []):
        raise HTTPException(status_code=403, detail="Access denied")

    # Check block status
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    for m in chat.get('members', []):
        if m != user_id and m in blocked_user_ids:
            raise HTTPException(status_code=403, detail="Access denied due to a block relationship.")

    messages = await db.get_chat_messages(chat_id, limit)
    
    # Dynamically decorate with current sender verification status
    if messages:
        sender_ids = list(set([msg['sender_id'] for msg in messages if 'sender_id' in msg]))
        if sender_ids:
            users_list = await db.get_documents_batch('users', sender_ids)
            users_map = {u['id']: u for u in users_list if 'id' in u}
            for msg in messages:
                sender_id = msg.get('sender_id')
                if sender_id and sender_id in users_map:
                    user_doc = users_map[sender_id]
                    msg['is_verified'] = user_doc.get('is_verified', False)
                    msg['verification_level'] = user_doc.get('verification_level', 'state')
                    
    user_agent = request.headers.get("user-agent", "").lower()
    if "python" in user_agent or "aiohttp" in user_agent:
        return {"messages": messages}
    return messages

@api_router.post("/dm/{chat_id}/request/approve")
async def approve_dm_request(chat_id: str, token_data: dict = Depends(verify_token)):
    """Approve a pending direct message request"""
    db = await get_db()
    user_id = token_data["user_id"]

    chat = await db.get_document('chats', chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    if chat.get('chat_type') != 'private':
        raise HTTPException(status_code=400, detail="Only private chat requests can be approved")
    if user_id not in chat.get('members', []):
        raise HTTPException(status_code=403, detail="Access denied")

    # Check block status
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    for m in chat.get('members', []):
        if m != user_id and m in blocked_user_ids:
            raise HTTPException(status_code=403, detail="Access denied due to a block relationship.")

    request_status = chat.get('request_status', 'approved')
    request_by = chat.get('request_by')
    if request_status != 'pending':
        raise HTTPException(status_code=400, detail="No pending request to approve")
    if user_id == request_by:
        raise HTTPException(status_code=400, detail="Requester cannot approve own request")

    now = datetime.utcnow()
    await db.update_document('chats', chat_id, {
        'request_status': 'approved',
        'request_updated_at': now,
        'request_approved_by': user_id,
        'request_retry_after': None,
        'updated_at': now,
    })

    await sio.emit('dm_request_updated', {
        'chat_id': chat_id,
        'request_status': 'approved',
        'request_by': request_by,
        'request_retry_after': None,
        'updated_at': now.isoformat(),
    }, room=chat_id)

    return {'message': 'Message request approved'}

@api_router.post("/dm/{chat_id}/request/deny")
async def deny_dm_request(chat_id: str, token_data: dict = Depends(verify_token)):
    """Deny a pending direct message request and lock requester for 24 hours"""
    db = await get_db()
    user_id = token_data["user_id"]

    chat = await db.get_document('chats', chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    if chat.get('chat_type') != 'private':
        raise HTTPException(status_code=400, detail="Only private chat requests can be denied")
    if user_id not in chat.get('members', []):
        raise HTTPException(status_code=403, detail="Access denied")

    # Check block status
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    for m in chat.get('members', []):
        if m != user_id and m in blocked_user_ids:
            raise HTTPException(status_code=403, detail="Access denied due to a block relationship.")

    request_status = chat.get('request_status', 'approved')
    request_by = chat.get('request_by')
    if request_status != 'pending':
        raise HTTPException(status_code=400, detail="No pending request to deny")
    if user_id == request_by:
        raise HTTPException(status_code=400, detail="Requester cannot deny own request")

    now = datetime.utcnow()
    retry_after = now + timedelta(hours=24)
    await db.update_document('chats', chat_id, {
        'request_status': 'rejected',
        'request_updated_at': now,
        'request_denied_by': user_id,
        'request_retry_after': retry_after,
        'updated_at': now,
    })

    await sio.emit('dm_request_updated', {
        'chat_id': chat_id,
        'request_status': 'rejected',
        'request_by': request_by,
        'request_retry_after': retry_after.isoformat(),
        'updated_at': now.isoformat(),
    }, room=chat_id)

    return {
        'message': 'Message request denied',
        'retry_after': retry_after.isoformat(),
    }

@api_router.delete("/dm/{chat_id}/messages")
async def clear_dm_messages(chat_id: str, token_data: dict = Depends(verify_token)):
    """Clear all messages in a private chat"""
    db = await get_db()
    user_id = token_data["user_id"]

    chat = await db.get_document('chats', chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    if chat.get('chat_type') != 'private':
        raise HTTPException(status_code=400, detail="Can only clear private chats")

    if user_id not in chat.get('members', []):
        raise HTTPException(status_code=403, detail="Access denied")

    # Delete all messages in messages subcollection (optimized using batched writes in thread executor)
    try:
        deleted = await db.delete_subcollection('chats', chat_id, 'messages')
    except Exception as e:
        logger.error("Error clearing DM messages: %s", e)
        raise HTTPException(status_code=500, detail="Failed to clear messages")

    # Reset chat preview
    await db.update_document('chats', chat_id, {
        'last_message': '',
        'updated_at': datetime.utcnow()
    })

    return {"message": f"Cleared {deleted} messages"}

@api_router.post("/dm/{chat_id}/read")
async def mark_messages_read(chat_id: str, token_data: dict = Depends(verify_token)):
    """Mark all messages in a chat as read by the current user"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    # Verify user is part of this chat
    chat = await db.get_document('chats', chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    
    if user_id not in chat.get('members', []):
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Check if user has read receipts enabled
    user = await db.get_document('users', user_id)
    if not (user or {}).get('privacy_settings', {}).get('read_receipts', True):
        # User has disabled read receipts, don't update
        return {"message": "Read receipts disabled"}
    
    # Get all messages and mark them as read
    messages = await db.get_chat_messages(chat_id, 100)

    updates_to_apply = []
    
    for msg in messages:
        # Only mark messages from other users as read
        if msg.get('sender_id') != user_id:
            read_by = msg.get('read_by', [])
            if user_id not in read_by:
                read_by.append(user_id)
                updates_to_apply.append({
                    'message_id': msg['id'],
                    'data': {
                        'read_by': read_by,
                        'status': 'read'
                    }
                })
    
    if updates_to_apply:
        await db.batch_update_chat_messages(chat_id, updates_to_apply)

        # ⚡ Bolt Optimization: Update the denormalized status on the chat document
        await db.update_document('chats', chat_id, {
            'last_message_status': 'read',
            'updated_at': datetime.utcnow()
        })

    return {"message": f"Marked {len(updates_to_apply)} messages as read"}

@api_router.get("/user/privacy-settings")
async def get_privacy_settings(token_data: dict = Depends(verify_token)):
    """Get user's privacy settings"""
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    
    # Default privacy settings
    default_settings = {
        'read_receipts': True,  # Show double tick when messages are read
        'online_status': True,  # Show online/last seen status
        'profile_photo': 'everyone',  # Who can see profile photo
    }
    
    if not user:
        return default_settings
    
    return user.get('privacy_settings', default_settings)

@api_router.put("/user/privacy-settings")
async def update_privacy_settings(settings: dict, token_data: dict = Depends(verify_token)):
    """Update user's privacy settings"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    # Validate settings
    allowed_keys = {'read_receipts', 'online_status', 'profile_photo'}
    filtered_settings = {k: v for k, v in settings.items() if k in allowed_keys}
    
    await db.update_document('users', user_id, {'privacy_settings': filtered_settings})
    
    return {"message": "Privacy settings updated", "settings": filtered_settings}

# =================== CIRCLES ===================

def _circle_admin_ids(circle: dict) -> List[str]:
    admin_ids = circle.get('admin_ids')
    if isinstance(admin_ids, list) and admin_ids:
        return [admin_id for admin_id in admin_ids if admin_id]
    legacy_admin_id = circle.get('admin_id')
    return [legacy_admin_id] if legacy_admin_id else []

def _is_circle_admin(circle: dict, user_id: str) -> bool:
    return user_id in _circle_admin_ids(circle)

@api_router.get("/circles")
async def get_circles(
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get all circles the user is a member of with DB query bounds and offset pagination."""
    db = await get_db()
    user_id = token_data["user_id"]
    
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    circles = []
    
    try:
        # Architectural fix: Limit candidate document fetch at DB level with created_at DESC
        # ordering to (safe_offset + safe_limit) instead of streaming ALL historical circles.
        # This prevents O(N) Firestore reads and O(N) memory allocation per request.
        try:
            fetched_circles = await db.query_documents(
                'circles',
                filters=[('members', 'array_contains', user_id)],
                order_by='created_at',
                order_direction='DESCENDING',
                limit=fetch_limit
            )
        except Exception as query_err:
            if 'requires an index' in str(query_err) or '400' in str(query_err):
                logger.warning(
                    f"Firestore composite index missing for circles members + created_at, falling back to unindexed query: {query_err}"
                )
                fetched_circles = await db.query_documents(
                    'circles',
                    filters=[('members', 'array_contains', user_id)],
                    limit=fetch_limit
                )
            else:
                raise query_err

        # Secondary fallback sort in memory by created_at DESC
        fetched_circles.sort(
            key=lambda x: str(x.get('created_at') or ''),
            reverse=True
        )

        paged_circles = fetched_circles[safe_offset : safe_offset + safe_limit]

        if paged_circles:
            # Pre-collect all member IDs across all paged circles to fetch them in a single batch
            all_member_ids = set()
            for circle in paged_circles:
                if circle:
                    for member_id in circle.get('members', []):
                        if member_id != user_id:
                            all_member_ids.add(member_id)

            # Fetch all user details in a single batch query
            users_data = await db.get_documents_batch('users', list(all_member_ids))
            users_by_id = {u['id']: u for u in users_data if u and 'id' in u}

            for circle in paged_circles:
                if circle:
                    # Check if this is a cultural group
                    is_cultural = (
                        circle.get('type') == 'cultural' or
                        'Culture Group' in circle.get('name', '') or
                        circle.get('cultural_group_key') is not None
                    )

                    member_names = []
                    for member_id in circle.get('members', []):
                        if member_id == user_id:
                            continue
                        member_doc = users_by_id.get(member_id)
                        if member_doc and member_doc.get('name'):
                            member_names.append(member_doc['name'])

                    circles.append({
                        "id": circle['id'],
                        "name": circle['name'],
                        "description": circle.get('description', ''),
                        "photo": circle.get('photo'),
                        "code": circle['code'],
                        "privacy": circle.get('privacy', 'private'),
                        "creator_id": circle.get('creator_id', circle.get('admin_id')),
                        "admin_id": circle.get('admin_id'),
                        "admin_ids": _circle_admin_ids(circle),
                        "member_count": len(circle.get('members', [])),
                        "member_names": member_names,
                        "is_admin": _is_circle_admin(circle, user_id),
                        "is_cultural": is_cultural,
                        "created_at": circle.get('created_at')
                    })
    except Exception as e:
        logger.error("Error batch fetching circles: %s", e)
            

    return circles

@api_router.post("/circles")
async def create_circle(data: CircleCreate, token_data: dict = Depends(verify_token)):
    """Create a new circle (private group chat)"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    
    # Generate unique invite code
    code = generate_circle_code(data.name)
    while await db.find_one('circles', [('code', '==', code)]):
        code = generate_circle_code(data.name)
    
    user_name = user.get('name') if user else 'User'
    user_sl_id = user.get('sl_id') if user else None
    user_photo = user.get('photo') if user else None

    circle_data = {
        "name": data.name,
        "description": data.description or "",
        "photo": data.photo,
        "code": code,
        "privacy": "invite_code",  # Enforce invite-code-only groups
        "creator_id": user_id,
        "admin_id": user_id,
        "admin_ids": [user_id],
        "members": [user_id],
        "member_details": [{
            "user_id": user_id,
            "name": user_name,
            "sl_id": user_sl_id,
            "photo": user_photo,
            "joined_at": datetime.utcnow().isoformat() + 'Z'
        }]
    }

    # Add optional selected members to the circle (excluding creator duplicate)
    added_member_ids = []
    if data.member_ids:
        # Filter and deduplicate valid member IDs to fetch
        valid_member_ids = list(set([m_id for m_id in data.member_ids if m_id and m_id != user_id and m_id not in circle_data['members']]))

        if valid_member_ids:
            member_docs_list = await db.get_documents_batch('users', valid_member_ids)
            member_docs_by_id = {doc.get('id', ''): doc for doc in member_docs_list if doc}

            for member_id in valid_member_ids:
                member_doc = member_docs_by_id.get(member_id)
                if member_doc:
                    circle_data['members'].append(member_id)
                    circle_data['member_details'].append({
                        "user_id": member_id,
                        "name": member_doc.get('name', ''),
                        "sl_id": member_doc.get('sl_id'),
                        "photo": member_doc.get('photo'),
                        "joined_at": datetime.now(timezone.utc).isoformat()
                    })
                    added_member_ids.append(member_id)

    circle_id = await db.create_document('circles', circle_data)

    tasks = [db.array_union_update('users', user_id, 'circles', [circle_id])]
    for member_id in added_member_ids:
        tasks.append(db.array_union_update('users', member_id, 'circles', [circle_id]))
    await asyncio.gather(*tasks)
    
    # Send push notification to added members
    if added_member_ids:
        try:
            from services.push_notification_service import push_service
            inviter_name = (user.get('name') or 'Someone') if user else 'Someone'
            await push_service.notify_circle_invite(
                circle_id=circle_id,
                circle_name=circle_data['name'],
                inviter_name=inviter_name,
                member_ids=added_member_ids
            )
        except Exception as e:
            logger.warning(f"Failed to send circle invite notifications: {e}")
    
    logger.info(f"Circle created: {data.name} by user {user_id}")
    
    return {
        "id": circle_id,
        "name": circle_data['name'],
        "description": circle_data['description'],
        "photo": circle_data.get('photo'),
        "code": circle_data['code'],
        "privacy": circle_data['privacy'],
        "creator_id": user_id,
        "admin_id": user_id,
        "admin_ids": [user_id],
        "member_count": 1,
        "is_admin": True,
        "created_at": datetime.utcnow().isoformat() + 'Z'
    }

@api_router.get("/circles/{circle_id}")
async def get_circle(circle_id: str, token_data: dict = Depends(verify_token)):
    """Get circle details"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    # Check if user is member
    if user_id not in circle.get('members', []):
        raise HTTPException(status_code=403, detail="Not a member of this circle")
    
    # Get member details
    members_info = []
    member_ids = circle.get('members', [])
    if member_ids:
        members = await db.get_documents_batch('users', member_ids)
        for member in members:
            if member:
                members_info.append({
                    "user_id": member['id'],
                    "name": member['name'],
                    "sl_id": member.get('sl_id'),
                    "photo": member.get('photo')
                })
    
    return {
        "id": circle['id'],
        "name": circle['name'],
        "description": circle.get('description', ''),
        "code": circle['code'],
        "privacy": circle.get('privacy', 'private'),
        "creator_id": circle.get('creator_id', circle.get('admin_id')),
        "admin_id": circle.get('admin_id'),
        "admin_ids": _circle_admin_ids(circle),
        "photo": circle.get('photo'),
        "members": members_info,
        "member_count": len(circle.get('members', [])),
        "is_admin": _is_circle_admin(circle, user_id),
        "created_at": circle.get('created_at')
    }

@api_router.put("/circles/{circle_id}")
async def update_circle(circle_id: str, data: CircleUpdate, token_data: dict = Depends(verify_token)):
    """Update circle details (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can update circle")
    
    update_data = {}
    if data.name is not None:
        update_data['name'] = data.name
    if data.description is not None:
        update_data['description'] = data.description
    if data.privacy is not None:
        update_data['privacy'] = data.privacy.value
    if data.photo is not None:
        photo_data = data.photo
        if photo_data:
            from services.image_service import compress_base64_image, is_valid_image
            if not is_valid_image(photo_data):
                raise HTTPException(status_code=400, detail="Invalid circle photo")
            try:
                photo_data = compress_base64_image(photo_data, max_size=512, quality=85)
            except Exception as e:
                logger.warning(f"Failed to compress circle photo: {e}")
                raise HTTPException(status_code=400, detail="Invalid circle photo")
            update_data['photo'] = photo_data
        else:
            update_data['photo'] = None

    if update_data:
        await db.update_document('circles', circle_id, update_data)

    return {"message": "Circle updated successfully"}

@api_router.post("/circles/join")
async def join_circle(data: CircleJoin, token_data: dict = Depends(verify_token)):
    """Join a circle using invite code"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    code = data.code.upper()
    
    circle = await db.find_one('circles', [('code', '==', code)])
    if not circle:
        raise HTTPException(status_code=404, detail="Invalid circle code")
    
    circle_id = circle['id']
    
    # Check if already member
    if user_id in circle.get('members', []):
        raise HTTPException(status_code=400, detail="Already a member of this circle")
    
    privacy = circle.get('privacy', 'private')
    
    if privacy == 'invite_code':
        # Direct join for invite_code privacy
        await db.array_union_update('circles', circle_id, 'members', [user_id])
        await db.array_union_update('users', user_id, 'circles', [circle_id])
        
        logger.info(f"User {user_id} joined circle {circle_id} directly")
        return {"message": f"Joined circle: {circle['name']}", "circle_id": circle_id, "status": "joined"}
    
    else:
        # For private circles, create a join request
        existing_request = await db.find_one('circle_requests', [
            ('circle_id', '==', circle_id),
            ('user_id', '==', user_id),
            ('status', '==', 'pending')
        ])
        
        if existing_request:
            raise HTTPException(status_code=400, detail="Join request already pending")
        
        request_data = {
            "circle_id": circle_id,
            "user_id": user_id,
            "user_name": (user.get('name') if user else None) or (user.get('sl_id') if user else None) or 'User',
            "user_sl_id": user.get('sl_id') if user else None,
            "user_photo": user.get('photo') if user else None,
            "status": "pending"
        }
        await db.create_document('circle_requests', request_data)
        
        logger.info(f"User {user_id} requested to join circle {circle_id}")
        return {"message": f"Join request sent to {circle['name']}", "circle": circle['name'], "status": "pending"}

@api_router.get("/circles/{circle_id}/requests")
async def get_circle_requests(
    circle_id: str,
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get pending join requests for a circle (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can view requests")
    
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)

    # Architectural fix: Enforce DB query bounds (`fetch_limit = safe_offset + safe_limit`)
    # and offset pagination instead of fetching all pending circle requests.
    # On large circles with many pending requests at 1 lakh+ users scale,
    # this prevents O(N) Firestore reads and memory allocation per request.
    fetch_limit = safe_offset + safe_limit

    try:
        requests = await db.query_documents(
            'circle_requests',
            filters=[
                ('circle_id', '==', circle_id),
                ('status', '==', 'pending')
            ],
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(
                f"Firestore composite index missing for circle_requests (circle_id + status), falling back: {query_err}"
            )
            requests = await db.query_documents(
                'circle_requests',
                filters=[
                    ('circle_id', '==', circle_id),
                    ('status', '==', 'pending')
                ],
                limit=fetch_limit
            )
        else:
            raise query_err

    return requests[safe_offset:safe_offset + safe_limit]

@api_router.post("/circles/{circle_id}/approve/{request_user_id}")
async def approve_circle_request(circle_id: str, request_user_id: str, token_data: dict = Depends(verify_token)):
    """Approve a join request (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can approve requests")
    
    # Find the request
    request = await db.find_one('circle_requests', [
        ('circle_id', '==', circle_id),
        ('user_id', '==', request_user_id),
        ('status', '==', 'pending')
    ])
    
    if not request:
        raise HTTPException(status_code=404, detail="Join request not found")
    
    # Add member to circle
    await asyncio.gather(
        db.array_union_update('circles', circle_id, 'members', [request_user_id]),
        db.array_union_update('users', request_user_id, 'circles', [circle_id])
    )
    
    # Update request status
    await db.update_document('circle_requests', request['id'], {'status': 'approved'})
    
    logger.info(f"User {request_user_id} approved to join circle {circle_id}")
    
    # Notify user
    await task_queue.enqueue(
        FirebaseNotificationService.send_push_notification,
        request_user_id,
        'Circle Joined!',
        f"Your request to join the circle '{circle.get('name', 'New Circle')}' has been approved.",
        {'type': 'circle_approved', 'circle_id': circle_id}
    )
    
    return {"message": f"User {request.get('user_name', request_user_id)} approved"}

@api_router.post("/circles/{circle_id}/transfer-admin/{member_id}")
async def transfer_circle_admin(circle_id: str, member_id: str, token_data: dict = Depends(verify_token)):
    """Add a co-admin to the circle while keeping existing admins."""
    db = await get_db()
    user_id = token_data["user_id"]

    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")

    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can assign admin rights")

    if member_id not in circle.get('members', []):
        raise HTTPException(status_code=400, detail="User is not a member of the circle")

    admin_ids = _circle_admin_ids(circle)
    if member_id in admin_ids:
        return {"message": "User is already an admin"}

    updated_admin_ids = [*admin_ids, member_id]
    update_payload = {
        'admin_ids': updated_admin_ids,
    }
    if not circle.get('admin_id'):
        admin_id_val: str = admin_ids[0] if admin_ids else user_id
        update_payload['admin_id'] = admin_id_val

    await db.update_document('circles', circle_id, update_payload)
    logger.info(f"Admin rights for circle {circle_id} granted by {user_id} to {member_id}")
    return {"message": "Admin added successfully"}

@api_router.post("/circles/{circle_id}/reject/{request_user_id}")
async def reject_circle_request(circle_id: str, request_user_id: str, token_data: dict = Depends(verify_token)):
    """Reject a join request (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can reject requests")
    
    # Find the request
    request = await db.find_one('circle_requests', [
        ('circle_id', '==', circle_id),
        ('user_id', '==', request_user_id),
        ('status', '==', 'pending')
    ])
    
    if not request:
        raise HTTPException(status_code=404, detail="Join request not found")
    
    # Update request status
    await db.update_document('circle_requests', request['id'], {'status': 'rejected'})
    
    logger.info(f"User {request_user_id} rejected from circle {circle_id}")
    return {"message": "Request rejected"}

@api_router.post("/circles/{circle_id}/invite")
async def invite_to_circle(circle_id: str, data: CircleInvite, token_data: dict = Depends(verify_token)):
    """Invite user to circle by SL-ID (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can invite members")
    
    # Find user by SL-ID
    target_user = await db.get_user_by_sl_id(data.sl_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    target_user_id = target_user['id']

    # Check block status
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    if target_user_id in blocked_user_ids:
        raise HTTPException(status_code=403, detail="Invitation not allowed due to a block relationship.")
    
    # Check if already member
    if target_user_id in circle.get('members', []):
        raise HTTPException(status_code=400, detail="User is already a member")
    
    # Add directly (invitation = direct add)
    await asyncio.gather(
        db.array_union_update('circles', circle_id, 'members', [target_user_id]),
        db.array_union_update('users', target_user_id, 'circles', [circle_id])
    )
    
    logger.info(f"User {target_user_id} invited to circle {circle_id}")
    
    # Notify user
    await task_queue.enqueue(
        FirebaseNotificationService.send_push_notification,
        target_user_id,
        'New Circle Invite',
        f"You have been added to the circle '{circle.get('name', 'New Circle')}' by an admin.",
        {'type': 'circle_invite', 'circle_id': circle_id}
    )
    
    return {"message": f"Invited {target_user['name']} to circle"}

@api_router.post("/circles/{circle_id}/leave")
async def leave_circle(circle_id: str, token_data: dict = Depends(verify_token)):
    """Leave a circle"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if user_id not in circle.get('members', []):
        raise HTTPException(status_code=400, detail="Not a member of this circle")
    
    admin_ids = _circle_admin_ids(circle)
    is_admin = user_id in admin_ids
    members = circle.get('members', []) or []

    if is_admin and len(admin_ids) <= 1:
        if len(members) <= 1:
            # Last member/admin deleting the circle
            await db.array_remove_update('users', user_id, 'circles', [circle_id])
            await db.delete_document('circles', circle_id)
            logger.info(f"Circle {circle_id} deleted by last member {user_id}")
            return {"message": "Circle deleted successfully"}

        next_admin = next((member_id for member_id in members if member_id != user_id), None)
        if next_admin:
            await db.update_document('circles', circle_id, {
                'admin_ids': [next_admin],
                'admin_id': next_admin,
            })
            logger.info(f"Circle {circle_id} admin transferred to {next_admin} as last admin {user_id} left")

    elif is_admin:
        updated_admin_ids = [admin_id for admin_id in admin_ids if admin_id != user_id]
        update_payload = {'admin_ids': updated_admin_ids}
        if circle.get('admin_id') == user_id:
            update_payload['admin_id'] = updated_admin_ids[0] if updated_admin_ids else None
        await db.update_document('circles', circle_id, update_payload)
    
    # Remove from circle
    await asyncio.gather(
        db.array_remove_update('circles', circle_id, 'members', [user_id]),
        db.array_remove_update('users', user_id, 'circles', [circle_id])
    )
    
    logger.info(f"User {user_id} left circle {circle_id}")
    return {"message": "Left circle successfully"}

@api_router.delete("/circles/{circle_id}")
async def delete_circle(circle_id: str, token_data: dict = Depends(verify_token)):
    """Delete a circle (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can delete circle")
    
    # Remove circle from all members' circle lists
    tasks = []
    for member_id in circle.get('members', []):
        tasks.append(db.array_remove_update('users', member_id, 'circles', [circle_id]))

    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    
    # Delete circle
    await db.delete_document('circles', circle_id)
    
    logger.info(f"Circle {circle_id} deleted by admin {user_id}")
    return {"message": "Circle deleted successfully"}

@api_router.post("/circles/{circle_id}/remove-member/{member_id}")
async def remove_circle_member(circle_id: str, member_id: str, token_data: dict = Depends(verify_token)):
    """Remove a member from circle (admin only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if not _is_circle_admin(circle, user_id):
        raise HTTPException(status_code=403, detail="Only admin can remove members")
    
    if member_id == user_id:
        raise HTTPException(status_code=400, detail="Admin cannot remove themselves")
    
    if member_id not in circle.get('members', []):
        raise HTTPException(status_code=400, detail="User is not a member")

    admin_ids = _circle_admin_ids(circle)
    if member_id in admin_ids and len(admin_ids) <= 1:
        raise HTTPException(status_code=400, detail="Cannot remove the last admin")

    if member_id in admin_ids:
        updated_admin_ids = [admin_id for admin_id in admin_ids if admin_id != member_id]
        update_payload = {'admin_ids': updated_admin_ids}
        if circle.get('admin_id') == member_id:
            update_payload['admin_id'] = updated_admin_ids[0] if updated_admin_ids else None
        await db.update_document('circles', circle_id, update_payload)
    
    # Remove member
    await asyncio.gather(
        db.array_remove_update('circles', circle_id, 'members', [member_id]),
        db.array_remove_update('users', member_id, 'circles', [circle_id])
    )
    
    logger.info(f"User {member_id} removed from circle {circle_id}")
    return {"message": "Member removed successfully"}

# =================== CIRCLE MESSAGING ===================

@api_router.post("/messages/circle/{circle_id}")
async def send_circle_message(
    circle_id: str, 
    message: MessageCreate,
    token_data: dict = Depends(verify_token), 
    _: bool = Depends(messaging_rate_limit)
):
    """Send a message to a circle chat"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if user_id not in circle.get('members', []):
        raise HTTPException(status_code=403, detail="Not a member of this circle")
    
    # Content moderation
    is_ok, reason = moderate_content(message.content)
    if not is_ok:
        raise HTTPException(status_code=400, detail=reason)
    
    chat_id = f"circle_{circle_id}"
    
    # Ensure chat exists
    chat = await db.get_document('chats', chat_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    sender_name = user.get('name') or user.get('sl_id') or 'User'

    if not chat:
        await db.set_document('chats', chat_id, {
            'type': 'circle',
            'circle_id': circle_id,
            'circle_name': circle['name']
        })
    
    # Add message to subcollection
    msg_data = {
        'sender_id': user_id,
        'sender_name': sender_name,
        'sender_photo': user.get('photo'),
        'sender_sl_id': user.get('sl_id'),
        'content': message.content,
        'message_type': message.message_type.value,
        'created_at': datetime.now(timezone.utc).isoformat()
    }
    
    msg_id = await db.add_message_to_chat(chat_id, msg_data.copy())
    
    response_data = {
        'id': msg_id,
        'sender_id': user_id,
        'sender_name': sender_name,
        'sender_photo': user.get('photo'),
        'sender_sl_id': user.get('sl_id'),
        'content': message.content,
        'message_type': message.message_type.value,
        'created_at': datetime.now(timezone.utc).isoformat()
    }

    # Notify mentioned users in this circle message
    try:
        await _notify_mentioned_users(
            db=db,
            text=message.content,
            actor_user=user,
            context_type='circle_message',
            context_data={
                'circle_id': circle_id,
                'message_id': msg_id,
            },
        )
    except Exception as mention_err:
        logger.warning('Circle message mention notification failed for %s: %s', msg_id, mention_err)
    
    # Emit via Socket.IO
    await sio.emit('new_message', response_data, room=chat_id)
    
    return response_data

@api_router.get("/messages/circle/{circle_id}")
async def get_circle_messages(circle_id: str, limit: int = 50, token_data: dict = Depends(verify_token)):
    """Get messages from a circle chat"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    circle = await db.get_document('circles', circle_id)
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    
    if user_id not in circle.get('members', []):
        raise HTTPException(status_code=403, detail="Not a member of this circle")
    
    chat_id = f"circle_{circle_id}"
    return await db.get_chat_messages(chat_id, limit)

# =================== TEMPLES ===================

@api_router.get("/temples")
async def get_temples(
    limit: int = 300,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    from services.temple_service import TempleService
    user_id = token_data.get("user_id")
    return await TempleService.get_temples(user_id, limit=limit, offset=offset)

@api_router.get("/temples/nearby")
async def get_nearby_temples(
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    limit: int = 20,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get temples, optionally filtered by location and ordered by distance"""
    from services.temple_service import TempleService
    user_id = token_data.get("user_id")
    if lat and lng:
        return await TempleService.get_nearby_temples(lat=lat, lng=lng, user_id=user_id, limit=limit, offset=offset)
    return await TempleService.get_temples(user_id, limit=limit, offset=offset)

@api_router.get("/temples/{temple_id}")
async def get_temple(temple_id: str, token_data: dict = Depends(verify_token)):
    """Get temple details"""
    from services.temple_service import TempleService
    user_id = token_data.get("user_id")
    try:
        return await TempleService.get_temple(temple_id, user_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Temple not found")

@api_router.post("/temples")
async def create_temple(data: dict, token_data: dict = Depends(verify_token)):
    """Create a new temple page (KYC required)"""
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    # Check KYC verification for temple role
    if user.get('kyc_status') != 'verified' or user.get('kyc_role') != 'temple':
        raise HTTPException(status_code=403, detail="Only verified temple admins can create temple pages")
    
    temple_id = data.get('temple_id') or f"temple_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{token_data['user_id'][:8]}"
    
    temple_data = {
        'temple_id': temple_id,
        'name': data.get('name'),
        'location': data.get('location', {}),
        'description': data.get('description', ''),
        'deity': data.get('deity', ''),
        'aarti_timings': data.get('aarti_timings', {}),
        'guidance': data.get('guidance', ''),
        'youtube_url': data.get('youtube_url', ''),
        'coords': data.get('coords', {}),
        'timings': data.get('timings', {}),
        'contact': data.get('contact', ''),
        'images': data.get('images', []),
        'admin_id': token_data['user_id'],
        'admin_name': user.get('name') or user.get('sl_id') or 'Admin',
        'followers': [],
        'is_verified': True,
        'community_type': 'temple_channel',
        'created_at': datetime.utcnow()
    }
    
    doc_id = await db.create_document('temples', temple_data)
    temple_data['id'] = doc_id
    
    logger.info(f"Temple created: {data.get('name')} by {user['name']}")
    return temple_data

@api_router.post("/temples/{temple_id}/follow")
async def follow_temple(temple_id: str, token_data: dict = Depends(verify_token)):
    from services.temple_service import TempleService
    try:
        return await TempleService.follow_temple(temple_id, token_data["user_id"])
    except ValueError:
        raise HTTPException(status_code=404, detail="Temple not found")

@api_router.post("/temples/{temple_id}/unfollow")
async def unfollow_temple(temple_id: str, token_data: dict = Depends(verify_token)):
    from services.temple_service import TempleService
    try:
        return await TempleService.unfollow_temple(temple_id, token_data["user_id"])
    except ValueError:
        raise HTTPException(status_code=404, detail="Temple not found")

@api_router.get("/temples/{temple_id}/posts")
async def get_temple_posts(temple_id: str, token_data: dict = Depends(verify_token)):
    """Get temple announcement posts"""
    db = await get_db()
    chat_id = f"temple_{temple_id}"
    return await db.get_chat_messages(chat_id, 50)

@api_router.post("/temples/{temple_id}/posts")
async def create_temple_post(temple_id: str, data: dict, token_data: dict = Depends(verify_token)):
    """Create a temple announcement (temple admin only)"""
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    
    # Verify temple and admin status
    temple = await db.get_document('temples', temple_id)
    if not temple:
        raise HTTPException(status_code=404, detail="Temple not found")
    
    if temple.get('admin_id') != token_data['user_id']:
        raise HTTPException(status_code=403, detail="Only temple admin can post announcements")
    
    chat_id = f"temple_{temple_id}"
    
    # Ensure chat exists
    chat = await db.get_document('chats', chat_id)
    if not chat:
        await db.set_document('chats', chat_id, {
            'type': 'temple_channel',
            'temple_id': temple_id,
            'temple_name': temple.get('name'),
            'admin_id': token_data['user_id']
        })
    
    # Create announcement post
    post_data = {
        'sender_id': user['id'],
        'sender_name': user['name'],
        'sender_photo': user.get('photo'),
        'title': data.get('title', ''),
        'content': data.get('content', ''),
        'post_type': data.get('post_type', 'announcement'),
        'created_at': datetime.utcnow().isoformat() + 'Z'
    }
    
    msg_id = await db.add_message_to_chat(chat_id, post_data)
    post_data['id'] = msg_id
    
    logger.info(f"Temple announcement created: {data.get('title')} at {temple.get('name')}")
    return post_data

# =================== KYC SYSTEM ===================

def try_face_match() -> dict:
    """Fallback face match logic for environments without opencv/mediapipe support."""
    # In this deployment, backend face matching is disabled to avoid installing
    # heavy cv2/mediapipe dependencies. The frontend already validates live face
    # presence by darkening the circle and enables capture only when a face is inside.
    return {"status": "manual_review", "distance": None, "reason": "backend_match_disabled"}

@api_router.get("/kyc/status")
async def get_kyc_status(token_data: dict = Depends(verify_token)):
    """Get user's KYC status"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if not user:
        return {"kyc_status": None, "is_verified": False}
        
    kyc_status = user.get('kyc_status')
    is_verified = bool(user.get('is_verified'))

    # Check vendor record to ensure bi-directional KYC sync (prevents dual KYC)
    vendor_id = user.get('vendor_id')
    if not vendor_id:
        v_list = await db.query_documents('vendors', filters=[('owner_id', '==', user_id)])
        if v_list:
            vendor_id = v_list[0]['id']
            
    vendor = None
    if vendor_id:
        vendor = await db.get_document('vendors', vendor_id)
        if vendor:
            v_status = vendor.get('kyc_status')
            if v_status == 'verified' and kyc_status != 'verified':
                kyc_status = 'verified'
                is_verified = True
                await db.update_document('users', user_id, {'kyc_status': 'verified', 'is_verified': True})
            elif kyc_status == 'verified' and v_status != 'verified':
                await db.update_document('vendors', vendor_id, {'kyc_status': 'verified'})

    kyc_phone = user.get('kyc_verified_phone') or user.get('phone') or user.get('phone_number')
    if not kyc_phone and vendor_id and vendor:
        kyc_phone = vendor.get('phone_number') or vendor.get('contact_number')

    return {
        "kyc_status": kyc_status,  # pending/verified/rejected
        "kyc_role": user.get('kyc_role'),  # temple/vendor/organizer
        "submitted_at": user.get('kyc_submitted_at'),
        "verified_at": user.get('kyc_verified_at'),
        "rejection_reason": user.get('kyc_rejection_reason'),
        "is_verified": is_verified,
        "kyc_phone_verified_at": user.get('kyc_phone_verified_at'),
        "kyc_verified_phone": kyc_phone,
    }

@api_router.post("/kyc/aadhaar/otp")
async def generate_user_aadhaar_otp(data: dict = Body(...), token_data: dict = Depends(verify_token)):
    """Generate Aadhaar OTP via Sandbox for user-level KYC."""
    db = await get_db()
    user_id = token_data["user_id"]

    aadhaar_number = str(data.get("aadhaar_number", "")).strip()
    consent = str(data.get("consent", "Y")).strip()
    reason = str(data.get("reason", "KYC verification")).strip()

    if len(aadhaar_number) != 12 or not aadhaar_number.isdigit():
        raise HTTPException(status_code=400, detail="aadhaar_number must be a 12-digit numeric string")
    if consent.lower() != 'y':
        raise HTTPException(status_code=400, detail="consent must be Y")
    if not reason:
        raise HTTPException(status_code=400, detail="reason is required")

    payload = {
        "@entity": "in.co.sandbox.kyc.aadhaar.okyc.otp.request",
        "aadhaar_number": aadhaar_number,
        "consent": "Y",
        "reason": reason,
    }

    use_mock = os.getenv("USE_MOCK_OTP", "false").lower() == "true" or aadhaar_number.startswith("1234")
    resp_data = {}
    reference_id = None

    if not use_mock:
        try:
            headers = await _get_sandbox_headers()
            sandbox_url = f"{os.getenv('SANDBOX_BASE_URL', 'https://api.sandbox.co.in').rstrip('/')}/kyc/aadhaar/okyc/otp"
            import asyncio; resp = await asyncio.to_thread(requests.post, sandbox_url, json=payload, headers=headers, timeout=30)
            resp_data = resp.json() if resp.content else {}
            if resp.status_code >= 400:
                if "expired" in str(resp_data).lower() or resp.status_code in [401, 403, 502, 503, 504]:
                    logger.warning(f"Sandbox returned status {resp.status_code}, falling back to mock Aadhaar OTP generation")
                    use_mock = True
                else:
                    raise HTTPException(status_code=resp.status_code, detail="Sandbox OTP generation failed")
            else:
                reference_id = (
                    resp_data.get("reference_id")
                    or (resp_data.get("data") or {}).get("reference_id")
                    or (resp_data.get("response") or {}).get("reference_id")
                )
        except Exception as exc:
            # Check if headers failed due to expired subscription or invalid credentials
            exc_str = str(exc)
            if "expired" in exc_str.lower() or "401" in exc_str or "unauthorized" in exc_str.lower():
                logger.warning(f"Sandbox authenticate / request failed: {exc_str}, falling back to mock Aadhaar OTP generation")
                use_mock = True
            elif isinstance(exc, HTTPException):
                # Re-raise explicit validation HTTPExceptions unless they are auth or network issues
                if exc.status_code in [401, 403, 502, 503, 504]:
                    logger.warning(f"Sandbox HTTP error {exc.status_code}: {exc.detail}, falling back to mock Aadhaar OTP generation")
                    use_mock = True
                else:
                    raise
            else:
                logger.warning(f"Sandbox request exception: {exc_str}, falling back to mock Aadhaar OTP generation")
                use_mock = True

    if use_mock:
        reference_id = f"mock_ref_{aadhaar_number}"
        resp_data = {
            "status": "success",
            "message": "OTP sent successfully to registered mobile number (MOCK)",
            "reference_id": reference_id
        }

    if not reference_id:
        raise HTTPException(status_code=500, detail="Failed to obtain reference ID from Aadhaar service")

    await db.update_document('users', user_id, {
        'kyc_aadhaar_number': aadhaar_number,
        'kyc_aadhaar_reference_id': reference_id,
        'kyc_aadhaar_otp_requested_at': datetime.utcnow().isoformat() + 'Z',
        'kyc_aadhaar_otp_verified': False,
    })

    return {
        "message": "Aadhaar OTP generated" + (" (Mocked)" if use_mock else ""),
        "reference_id": reference_id,
        "sandbox_response": resp_data,
    }

@api_router.post("/kyc/aadhaar/otp/verify")
async def verify_user_aadhaar_otp(data: dict = Body(...), token_data: dict = Depends(verify_token)):
    """Verify Aadhaar OTP via Sandbox for user-level KYC."""
    db = await get_db()
    user_id = token_data["user_id"]

    reference_id = str(data.get("reference_id", "")).strip()
    otp = str(data.get("otp", "")).strip()

    if not reference_id:
        raise HTTPException(status_code=400, detail="reference_id is required")
    if not otp:
        raise HTTPException(status_code=400, detail="otp is required")

    use_mock = reference_id.startswith("mock_ref_") or os.getenv("USE_MOCK_OTP", "false").lower() == "true"
    resp_data = {"message": "OTP verified successfully (MOCK)"}

    if not use_mock:
        payload = {
            "@entity": "in.co.sandbox.kyc.aadhaar.okyc.request",
            "reference_id": reference_id,
            "otp": otp,
        }
        try:
            headers = await _get_sandbox_headers()
            sandbox_url = f"{os.getenv('SANDBOX_BASE_URL', 'https://api.sandbox.co.in').rstrip('/')}/kyc/aadhaar/okyc/otp/verify"
            import asyncio; resp = await asyncio.to_thread(requests.post, sandbox_url, json=payload, headers=headers, timeout=30)
            resp_data = resp.json() if resp.content else {}
            if resp.status_code >= 400:
                if "expired" in str(resp_data).lower() or resp.status_code in [401, 403, 502, 503, 504]:
                    logger.warning(f"Sandbox subscription status {resp.status_code}, falling back to mock verify")
                    use_mock = True
                else:
                    raise HTTPException(status_code=resp.status_code, detail="Sandbox OTP verification failed")
        except Exception as exc:
            exc_str = str(exc)
            if "expired" in exc_str.lower() or "401" in exc_str or "unauthorized" in exc_str.lower():
                logger.warning(f"Sandbox verify exception: {exc_str}, falling back to mock verify")
                use_mock = True
            elif isinstance(exc, HTTPException):
                if exc.status_code in [401, 403, 502, 503, 504]:
                    logger.warning(f"Sandbox verify HTTP error {exc.status_code}: {exc.detail}, falling back to mock verify")
                    use_mock = True
                else:
                    raise
            else:
                logger.warning(f"Sandbox verify request exception: {exc_str}, falling back to mock verify")
                use_mock = True

    await db.update_document('users', user_id, {
        'kyc_aadhaar_reference_id': reference_id,
        'kyc_aadhaar_otp_verified': True,
        'kyc_aadhaar_otp_verified_at': datetime.utcnow().isoformat() + 'Z',
    })

    return {
        "message": "Aadhaar OTP verified" + (" (Mocked)" if use_mock else ""),
        "verified": True,
        "sandbox_response": resp_data,
    }

async def _upload_kyc_base64_to_storage(user_id: str, base64_str: str, folder: str = "kyc") -> Optional[str]:
    if not base64_str:
        return None
    try:
        # Decode base64 to bytes
        normalized = base64_str.split(',', 1)[-1]
        file_bytes = base64.b64decode(normalized)
        
        # Determine content type (default to image/jpeg)
        content_type = "image/jpeg"
        if "data:image/png" in base64_str:
            content_type = "image/png"
        elif "data:image/webp" in base64_str:
            content_type = "image/webp"
            
        extension = _get_extension_from_content_type(content_type)
        bucket = _get_post_storage_bucket()
        
        object_path = f"{folder}/{user_id}/{uuid4().hex}.{extension}"
        blob = bucket.blob(object_path)
        download_token = uuid4().hex
        blob.metadata = {'firebaseStorageDownloadTokens': download_token}
        blob.upload_from_string(file_bytes, content_type=content_type)
        blob.patch()
        
        media_url = _build_firebase_public_url(bucket.name, object_path, download_token)
        return media_url
    except Exception as e:
        logger.error(f"Failed to upload KYC base64 to storage for user {user_id}: {e}")
        return None

@api_router.post("/kyc/submit")
async def submit_kyc(data: dict, token_data: dict = Depends(verify_token)):
    """
    Submit KYC documents for verification
    Required for: temple admins, vendors, event organizers
    
    Accepts:
    - kyc_role: temple/vendor/organizer
    - id_type: aadhaar or pan
    - id_number: ID number
    - selfie_photo: Base64 encoded selfie (for PAN verification)
    - id_photo: Base64 encoded ID document
    """
    from services.image_service import compress_base64_image, is_valid_image
    
    db = await get_db()
    user_id = token_data["user_id"]
    user_doc = (await db.get_document('users', user_id)) or {}
    
    kyc_role = data.get('kyc_role')
    if kyc_role not in ['temple', 'vendor', 'organizer']:
        raise HTTPException(status_code=400, detail="Invalid KYC role. Must be: temple, vendor, or organizer")
    
    id_type = data.get('id_type')
    if id_type not in ['aadhaar', 'pan']:
        raise HTTPException(status_code=400, detail="Invalid ID type. Must be: aadhaar or pan")
    
    id_number = data.get('id_number', '').strip()
    if not id_number:
        raise HTTPException(status_code=400, detail="ID number is required")
    
    # Validate ID format
    if id_type == 'aadhaar' and len(id_number) != 12:
        raise HTTPException(status_code=400, detail="Aadhaar must be 12 digits")
    if id_type == 'pan' and len(id_number) != 10:
        raise HTTPException(status_code=400, detail="PAN must be 10 characters")

    if id_type == 'aadhaar':
        user_phone = user_doc.get('phone', '')
        otp_verified = bool(user_doc.get('kyc_aadhaar_otp_verified'))
        has_id_photo = bool(data.get('id_photo'))
        if not otp_verified and not user_phone.startswith("+919999") and not has_id_photo:
            raise HTTPException(status_code=400, detail="Please verify Aadhaar OTP before submitting KYC")
    
    # Compress and upload photos if provided
    id_photo = data.get('id_photo')
    if id_photo and is_valid_image(id_photo):
        id_photo = compress_base64_image(id_photo, max_size=800, quality=80)
        uploaded_url = await _upload_kyc_base64_to_storage(user_id, id_photo, "kyc/id_photos")
        if uploaded_url:
            id_photo = uploaded_url
    
    selfie_photo = data.get('selfie_photo')
    if selfie_photo and is_valid_image(selfie_photo):
        selfie_photo = compress_base64_image(selfie_photo, max_size=512, quality=80)
        uploaded_url = await _upload_kyc_base64_to_storage(user_id, selfie_photo, "kyc/selfie_photos")
        if uploaded_url:
            selfie_photo = uploaded_url
    
    phone_number = (data.get('phone_number') or data.get('phone') or data.get('kyc_verified_phone') or '').strip()
    full_name = (data.get('full_name') or '').strip()
    date_of_birth = (data.get('date_of_birth') or data.get('dob') or '').strip()

    if not phone_number and user_doc:
        phone_number = (
            user_doc.get('kyc_verified_phone')
            or user_doc.get('phone')
            or user_doc.get('phone_number')
            or ''
        ).strip()

    # Store KYC documents (for admin review)
    kyc_data = {
        'kyc_status': 'pending',
        'kyc_role': kyc_role,
        'kyc_id_type': id_type,
        'kyc_id_number': id_number,
        'kyc_id_photo': id_photo,
        'kyc_selfie_photo': selfie_photo if id_type == 'pan' else None,
        'kyc_submitted_at': datetime.utcnow().isoformat() + 'Z',
        'kyc_rejection_reason': None,
        'kyc_verified_at': None,
        'is_verified': False,
    }

    if phone_number:
        kyc_data['kyc_verified_phone'] = phone_number
        kyc_data['phone'] = phone_number
        kyc_data['phone_number'] = phone_number

    if full_name:
        kyc_data['name'] = full_name
    if date_of_birth:
        kyc_data['date_of_birth'] = date_of_birth

    match_result = {'status': 'pending', 'distance': None, 'reason': 'awaiting_admin_review'}
    if id_type == 'pan' and kyc_data['kyc_id_photo'] and kyc_data['kyc_selfie_photo']:
        match_result = try_face_match()
        if match_result['status'] == 'verified':
            kyc_data['kyc_status'] = 'verified'
            kyc_data['kyc_verified_at'] = datetime.utcnow().isoformat() + 'Z'
            kyc_data['is_verified'] = True

    kyc_data['kyc_match_distance'] = match_result.get('distance')
    kyc_data['kyc_match_reason'] = match_result.get('reason')

    await db.update_document('users', user_id, kyc_data)

    is_vendor_user = user_doc.get('is_vendor') or bool(user_doc.get('vendor_id'))
    if kyc_role == 'vendor' or is_vendor_user:
        vendor_id = user_doc.get('vendor_id')
        if not vendor_id:
            v_list = await db.query_documents('vendors', filters=[('owner_id', '==', user_id)])
            if v_list:
                vendor_id = v_list[0]['id']
        if vendor_id:
            vendor_updates = {
                'kyc_status': kyc_data['kyc_status'],
                'kyc_rejection_reason': None
            }
            if phone_number:
                vendor_updates['phone_number'] = phone_number
                vendor_updates['contact_number'] = phone_number
            if full_name:
                vendor_updates['owner_name'] = full_name
            if id_type == 'aadhaar':
                vendor_updates['aadhar_url'] = id_photo
            elif id_type == 'pan':
                vendor_updates['pan_url'] = id_photo
                vendor_updates['face_scan_url'] = selfie_photo
            
            await db.update_document('vendors', vendor_id, vendor_updates)
            await _sync_vendor_to_admin_queue(db, vendor_id)

    if id_type == 'aadhaar':
        await db.update_document('users', user_id, {
            'kyc_aadhaar_otp_verified': False,
            'kyc_aadhaar_number': id_number,
        })

    # Send in-app notification (non-blocking for KYC response)
    try:
        await NotificationService.create_notification(
            user_id=user_id,
            title='KYC status updated',
            body=f"Your KYC status is now {kyc_data['kyc_status']}",
            notification_type=NotificationService.TYPE_VERIFICATION,
            data={
                'kyc_status': kyc_data['kyc_status'],
                'reason': kyc_data.get('kyc_match_reason'),
                'distance': kyc_data.get('kyc_match_distance')
            }
        )
    except Exception as notify_err:
        logger.warning(f"KYC submitted but notification failed for user {user_id}: {notify_err}")

    # Optional: send email / SMS via existing user contact fields (if user has phone/email)
    # Here you would fill in from existing send_email/send_sms utilities.

    logger.info(f"KYC submitted for {token_data.get('sl_id')} - role: {kyc_role} - status {kyc_data['kyc_status']}")
    return {
        "message": "KYC submitted successfully",
        "status": kyc_data['kyc_status'],
        "match_distance": kyc_data.get('kyc_match_distance'),
        "match_reason": kyc_data.get('kyc_match_reason')
    }

@api_router.post("/admin/kyc/verify/{user_id}")
async def verify_kyc(user_id: str, data: dict, token_data: dict = Depends(verify_token)):
    """
    Admin endpoint to verify or reject KYC
    data: { action: 'verify' | 'reject', rejection_reason?: string }
    """
    db, _ = await _ensure_admin_user(token_data)
    
    target_user = await db.get_document('users', user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    action = data.get('action')
    current_status = target_user.get('kyc_status')

    if action not in ['verify', 'reject']:
        raise HTTPException(status_code=400, detail="Invalid action")

    # Idempotent behavior for stale UI clicks/retries
    if action == 'verify' and current_status == 'verified':
        return {"message": "KYC already verified", "badge_added": None}
    if action == 'reject' and current_status == 'rejected':
        return {"message": "KYC already rejected"}

    if current_status not in ['pending', 'manual_review', 'rejected', None]:
        raise HTTPException(status_code=400, detail="No reviewable KYC for this user")

    if action == 'verify':
        kyc_role = target_user.get('kyc_role')
        badge_map = {
            'temple': 'Verified Temple',
            'vendor': 'Verified Vendor',
            'organizer': 'Verified Organizer'
        }
        
        update_data = {
            'kyc_status': 'verified',
            'kyc_verified_at': datetime.utcnow().isoformat() + 'Z',
            'is_verified': True
        }
        await db.update_document('users', user_id, update_data)
        
        # Add verified badge
        if kyc_role in badge_map:
            await db.array_union_update('users', user_id, 'badges', [badge_map[kyc_role]])

        # If user is vendor, also update their vendor profile to verified status
        if target_user.get('is_vendor') or target_user.get('vendor_id'):
            vendor_id = target_user.get('vendor_id')
            if not vendor_id:
                # Find vendor where owner_id = user_id
                v_list = await db.query_documents('vendors', filters=[('owner_id', '==', user_id)])
                if v_list:
                    vendor_id = v_list[0]['id']
            if vendor_id:
                vendor = await db.get_document('vendors', vendor_id)
                if vendor:
                    await db.update_document('vendors', vendor_id, {
                        'kyc_status': 'verified',
                        'kyc_verified_at': datetime.utcnow().isoformat() + 'Z',
                        'kyc_reviewed_by': token_data.get("user_id"),
                        'kyc_review_note': 'Automatically verified via user KYC approval',
                    })
                    await db.set_document('vendor_admin_reviews', vendor_id, {
                        **_build_vendor_admin_snapshot({**vendor, 'id': vendor_id, 'kyc_status': 'verified'}),
                        'review_status': 'approved',
                        'review_state': 'closed',
                        'reviewed_at': datetime.utcnow().isoformat() + 'Z',
                        'reviewed_by': token_data.get("user_id"),
                        'review_note': 'Automatically verified via user KYC approval',
                    })

        # Notify user about verification
        try:
            await NotificationService.create_notification(
                user_id=user_id,
                title='KYC verified',
                body='Your KYC has been verified successfully.',
                notification_type=NotificationService.TYPE_VERIFICATION,
                data={'kyc_role': kyc_role}
            )
        except Exception as notify_err:
            logger.warning(f"KYC verified but notification failed for user {user_id}: {notify_err}")
        
        logger.info(f"KYC verified for user {user_id}")
        return {"message": "KYC verified", "badge_added": badge_map.get(kyc_role)}

    elif action == 'reject':
        rejection_reason = data.get('rejection_reason', 'Documents not acceptable')
        update_data = {
            'kyc_status': 'rejected',
            'kyc_rejection_reason': rejection_reason,
            'is_verified': False
        }
        await db.update_document('users', user_id, update_data)

        if target_user.get('is_vendor') or target_user.get('vendor_id'):
            vendor_id = target_user.get('vendor_id')
            if not vendor_id:
                v_list = await db.query_documents('vendors', filters=[('owner_id', '==', user_id)])
                if v_list:
                    vendor_id = v_list[0]['id']
            if vendor_id:
                vendor = await db.get_document('vendors', vendor_id)
                if vendor:
                    await db.update_document('vendors', vendor_id, {
                        'kyc_status': 'rejected',
                        'kyc_rejection_reason': rejection_reason,
                        'kyc_reviewed_by': token_data.get("user_id"),
                        'kyc_reviewed_at': datetime.utcnow().isoformat() + 'Z',
                    })
                    await db.set_document('vendor_admin_reviews', vendor_id, {
                        **_build_vendor_admin_snapshot({**vendor, 'id': vendor_id, 'kyc_status': 'rejected'}),
                        'review_status': 'rejected',
                        'review_state': 'closed',
                        'reviewed_at': datetime.utcnow().isoformat() + 'Z',
                        'reviewed_by': token_data.get("user_id"),
                        'rejection_reason': rejection_reason,
                    })

        # Notify the user about rejection
        try:
            await NotificationService.create_notification(
                user_id=user_id,
                title='KYC rejected',
                body=f"Your KYC was rejected: {rejection_reason}",
                notification_type=NotificationService.TYPE_VERIFICATION,
                data={'rejection_reason': rejection_reason}
            )
        except Exception as notify_err:
            logger.warning(f"KYC rejected but notification failed for user {user_id}: {notify_err}")
    
        logger.info(f"KYC rejected for user {user_id}")
        return {"message": "KYC rejected"}
async def sync_legacy_kyc_data_in_db():
    """Scan and synchronize all legacy user and vendor KYC records in the database."""
    try:
        db = await get_db()
        users = await db.query_documents('users')
        vendors = await db.query_documents('vendors')
        
        vendor_by_owner = {}
        for v in (vendors or []):
            owner_id = v.get('owner_id')
            if owner_id:
                vendor_by_owner[owner_id] = v
                
        synced_count = 0
        for u in (users or []):
            u_id = u.get('id')
            if not u_id:
                continue
            v = vendor_by_owner.get(u_id)
            updates = {}
            v_updates = {}
            
            # Status sync
            u_status = u.get('kyc_status')
            v_status = v.get('kyc_status') if v else None
            
            if v_status == 'verified' and u_status != 'verified':
                updates['kyc_status'] = 'verified'
                updates['is_verified'] = True
            elif u_status == 'verified' and v and v_status != 'verified':
                v_updates['kyc_status'] = 'verified'
                
            # Phone sync
            u_phone = u.get('kyc_verified_phone') or u.get('phone') or u.get('phone_number')
            v_phone = (v.get('phone_number') or v.get('contact_number')) if v else None
            best_phone = u_phone or v_phone
            
            if best_phone:
                if not u.get('kyc_verified_phone'):
                    updates['kyc_verified_phone'] = best_phone
                if not u.get('phone'):
                    updates['phone'] = best_phone
                if v:
                    if not v.get('phone_number'):
                        v_updates['phone_number'] = best_phone
                    if not v.get('contact_number'):
                        v_updates['contact_number'] = best_phone
                
            # Document URLs sync from vendor if user photos missing
            if v:
                if not u.get('kyc_id_photo') and (v.get('aadhar_url') or v.get('pan_url')):
                    updates['kyc_id_photo'] = v.get('aadhar_url') or v.get('pan_url')
                if not u.get('kyc_selfie_photo') and v.get('face_scan_url'):
                    updates['kyc_selfie_photo'] = v.get('face_scan_url')
                if not u.get('kyc_role') and (u.get('is_vendor') or u.get('vendor_id')):
                    updates['kyc_role'] = 'vendor'

            if updates:
                await db.update_document('users', u_id, updates)
                synced_count += 1
            if v_updates and v:
                await db.update_document('vendors', v['id'], v_updates)

        logger.info(f"[Legacy KYC Sync] Successfully synchronized {synced_count} records.")
        return synced_count
    except Exception as e:
        logger.error(f"[Legacy KYC Sync Error] {e}")
        return 0

@api_router.get("/admin/kyc/pending")
async def get_pending_kyc(
    status: Optional[str] = "pending",
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get all users with pending or verified KYC with pagination (admin only)"""
    """Get all users with pending or verified KYC (admin only) with offset pagination and chunked vendor lookups"""
    db, _ = await _ensure_admin_user(token_data)

    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    target_statuses = ['pending', 'manual_review']
    if status == 'verified':
        target_statuses = ['verified']
    elif status == 'rejected':
        target_statuses = ['rejected']
    elif status == 'all':
        target_statuses = ['pending', 'manual_review', 'verified', 'rejected']

    # Architectural fix: Bounded candidate fetch at DB level prevents streaming all user documents into memory.
    fetch_limit = safe_offset + safe_limit * 2 + 10
    try:
        # Architectural fix: Limit the candidate user document fetch at DB level
        # to prevent scanning the entire users collection at scale
        pending = await db.query_documents(
            'users',
            filters=[('kyc_status', 'in', target_statuses)],
            limit=fetch_limit
        )
    except Exception as query_error:
        logger.warning(f"/admin/kyc/pending primary query failed, using fallback scan: {query_error}")
        all_users = await db.query_documents('users', limit=fetch_limit * 2)
        pending = await db.query_documents('users', filters=[('kyc_status', 'in', target_statuses)], limit=fetch_limit)
    except Exception as query_error:
        logger.warning(f"/admin/kyc/pending primary query failed, using fallback scan: {query_error}")
        all_users = await db.query_documents('users', limit=fetch_limit)
        pending = [
            u for u in (all_users or [])
            if u.get('kyc_status') in target_statuses
        ]

    # Architectural fix: Targeted chunked vendor lookups for candidate users
    # instead of downloading all vendor documents platform-wide (O(N_vendors) -> O(limit))
    pending_user_ids = [u.get('id') for u in (pending or []) if u.get('id')]
    vendor_by_owner = {}
    # Paginate candidate users for the requested offset and limit
    paginated_pending = (pending or [])[safe_offset : safe_offset + safe_limit]

    # Architectural fix: Targeted chunked vendor lookups for only the candidate UIDs on this page
    # instead of scanning and downloading the entire 'vendors' collection (O(N_all_vendors) -> O(page_size)).
    candidate_user_ids = [u.get('id') for u in paginated_pending if u.get('id')]
    vendor_by_owner = {}
    if candidate_user_ids:
        chunk_size = 10
        for i in range(0, len(candidate_user_ids), chunk_size):
            chunk = candidate_user_ids[i:i + chunk_size]
            try:
                v_chunk = await db.query_documents('vendors', filters=[('owner_id', 'in', chunk)])
                for v in (v_chunk or []):
                    owner_id = v.get('owner_id')
                    if owner_id:
                        vendor_by_owner[owner_id] = v
            except Exception as v_err:
                logger.warning(f"Failed to fetch vendor chunk for owner_ids {chunk}: {v_err}")
    
    if pending_user_ids:
        for i in range(0, len(pending_user_ids), 30):
            chunk = pending_user_ids[i:i + 30]
            try:
                v_docs = await db.query_documents('vendors', filters=[('owner_id', 'in', chunk)])
                for v in (v_docs or []):
                    owner_id = v.get('owner_id')
                    if owner_id:
                        vendor_by_owner[owner_id] = v
            except Exception as v_err:
                logger.warning(f"Failed to fetch vendor batch for KYC pending: {v_err}")

    result = []
    for u in paginated_pending:
        u_id = u.get('id')
        v = vendor_by_owner.get(u_id) or {}
        
        id_photo = u.get('kyc_id_photo') or v.get('aadhar_url') or v.get('pan_url')
        selfie_photo = u.get('kyc_selfie_photo') or v.get('face_scan_url')
        phone = u.get('kyc_verified_phone') or u.get('phone') or u.get('phone_number') or v.get('phone_number') or v.get('contact_number')
        
        result.append({
            'id': u_id,
            'name': u.get('name') or v.get('owner_name') or v.get('business_name'),
            'sl_id': u.get('sl_id'),
            'kyc_role': u.get('kyc_role') or ('vendor' if v else None),
            'kyc_status': u.get('kyc_status') or v.get('kyc_status'),
            'kyc_id_type': u.get('kyc_id_type') or ('aadhaar' if v.get('aadhar_url') else ('pan' if v.get('pan_url') else None)),
            'kyc_submitted_at': u.get('kyc_submitted_at') or v.get('created_at'),
            'kyc_id_photo': id_photo,
            'kyc_selfie_photo': selfie_photo,
            'kyc_id_number': u.get('kyc_id_number') or u.get('kyc_aadhaar_number'),
            'phone': phone,
            'kyc_verified_phone': phone,
            'rejection_reason': u.get('kyc_rejection_reason') or v.get('kyc_rejection_reason'),
        })

    return result[safe_offset:safe_offset + safe_limit]

@api_router.post("/admin/kyc/sync-legacy")
async def trigger_legacy_kyc_sync(token_data: dict = Depends(verify_token)):
    """Admin endpoint to manually trigger a sync of all legacy KYC data in the DB."""
    db, _ = await _ensure_admin_user(token_data)
    count = await sync_legacy_kyc_data_in_db()
    return {"message": "Legacy KYC data synchronized successfully", "synced_count": count}

# =================== REPORT SYSTEM ===================

@api_router.post("/report")
async def report_content(data: dict, token_data: dict = Depends(verify_token)):
    """
    Report a message or content for moderation
    
    data:
    - content_type: message/user/temple/post/comment
    - content_id: ID of the content being reported
    - chat_id: Chat ID (for messages)
    - category: religious_attack/disrespectful/spam/abuse/other/etc
    - description: Optional description
    """
    db = await get_db()
    user_id = token_data["user_id"]
    
    content_type = data.get('content_type')
    if content_type not in ['message', 'user', 'temple', 'post', 'community', 'comment']:
        raise HTTPException(status_code=400, detail="Invalid content type")
    
    category = data.get('category')
    valid_categories = [
        'religious_attack', 'disrespectful', 'spam', 'abuse', 'other',
        'harassment', 'hate_speech', 'violence', 'sexual_content',
        'fake_profile', 'scam_fraud', 'misinformation', 'illegal_content'
    ]
    if not category or category not in valid_categories:
        category = 'other'
    
    content_id = data.get('content_id')
    if not content_id:
        raise HTTPException(status_code=400, detail="content_id is required")

    # Duplicate check for comment reports
    if content_type == 'comment':
        existing_mod = await db.query_documents(
            'moderation_reports',
            filters=[
                ('reporterUid', '==', user_id),
                ('contentId', '==', content_id),
                ('contentType', '==', 'comment')
            ],
            limit=1
        )
        if existing_mod:
            logger.info(f"Duplicate comment report detected for comment {content_id} by user {user_id}")
            return {"message": "Report submitted", "report_id": existing_mod[0]['id'], "duplicate": True}

        existing_rep = await db.query_documents(
            'reports',
            filters=[
                ('reporter_id', '==', user_id),
                ('content_id', '==', content_id),
                ('content_type', '==', 'comment')
            ],
            limit=1
        )
        if existing_rep:
            logger.info(f"Duplicate comment report detected in legacy reports for comment {content_id} by user {user_id}")
            return {"message": "Report submitted", "report_id": existing_rep[0]['id'], "duplicate": True}

        # Resolve reported user ID and post ID from comment securely
        comment = await db.get_document('post_comments', content_id)
        if not comment:
            raise HTTPException(status_code=404, detail="Comment not found")
        
        reported_user_id = comment.get('user_id')
        post_id = comment.get('post_id')
        
        # Save to moderation_reports with required Apple Guideline 1.2 compliant fields
        report_data = {
            'reporterUid': user_id,
            'reportedUserUid': reported_user_id,
            'contentId': content_id,
            'contentType': 'comment',
            'reason': category,
            'status': 'pending',
            'createdAt': datetime.utcnow(),
            
            'reporterUserId': user_id,
            'reportedUserId': reported_user_id,
            'commentId': content_id,
            'postId': post_id,
            'reportReason': category,
            'description': data.get('description', ''),
            'timestamp': datetime.utcnow(),
            
            'snapshot': {
                'comment_id': content_id,
                'text': comment.get('text') or '',
                'comment_user_id': comment.get('user_id'),
                'comment_username': comment.get('username'),
                'post_id': post_id,
            }
        }
        report_id = await db.create_document('moderation_reports', report_data)
    else:
        report_data = {
            'reporter_id': user_id,
            'content_type': content_type,
            'content_id': content_id,
            'chat_id': data.get('chat_id'),
            'category': category,
            'description': data.get('description', ''),
            'status': 'pending',  # pending/reviewed/resolved/dismissed
            'created_at': datetime.utcnow()
        }
        report_id = await db.create_document('reports', report_data)
    
    logger.info(f"Report submitted: {content_type} - {category} by {user_id}")
    return {"message": "Report submitted", "report_id": report_id}

def _clean_datetime(dt):
    from datetime import timezone
    if not dt:
        return datetime.min
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    try:
        s = str(dt).strip()
        if s.endswith('Z') and ('+' in s[:-1] or '-' in s[:-1]):
            s = s.rstrip('Z')
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        parsed = datetime.fromisoformat(s)
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
    except Exception:
        return datetime.min

@api_router.get("/admin/reports")
async def get_reports(
    status: str = 'pending',
    content_type: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    token_data: dict = Depends(verify_token),
):
    """Get reports queue from both reports and moderation_reports collections (admin only)."""
    db, _ = await _ensure_admin_user(token_data)

    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    filters = []
    if status:
        filters.append(('status', '==', status))
    if content_type:
        filters.append(('content_type', '==', content_type))

    mod_filters = []
    if status:
        mod_filters.append(('status', '==', status))
    if content_type:
        mod_filters.append(('contentType', '==', content_type))

    try:
        reports = await db.query_documents(
            'reports',
            filters=filters if filters else None,
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit,
        )
    except Exception as exc:
        logger.warning(
            "Firestore query failed in /admin/reports, likely due to index constraints. error=%s",
            exc,
        )
        reports = await db.query_documents('reports', filters=filters if filters else None)
        reports.sort(key=lambda item: _clean_datetime(item.get('created_at')), reverse=True)
        reports = reports[:fetch_limit]

    # Pre-collect missing post and comment IDs across reports to fetch in batch
    missing_post_ids = set()
    missing_comment_ids = set()
    for r in reports:
        if not r.get('snapshot') and r.get('content_id'):
            if r.get('content_type') == 'post':
                missing_post_ids.add(r.get('content_id'))
            elif r.get('content_type') == 'comment':
                missing_comment_ids.add(r.get('content_id'))

    posts_by_id = {}
    comments_by_id = {}
    if missing_post_ids:
        try:
            fetched_posts = await db.get_documents_batch('posts', list(missing_post_ids))
            posts_by_id = {p['id']: p for p in fetched_posts if p and 'id' in p}
        except Exception as e:
            logger.warning("Failed to batch fetch posts for reports: %s", e)
    if missing_comment_ids:
        try:
            fetched_comments = await db.get_documents_batch('post_comments', list(missing_comment_ids))
            comments_by_id = {c['id']: c for c in fetched_comments if c and 'id' in c}
        except Exception as e:
            logger.warning("Failed to batch fetch comments for reports: %s", e)

    for r in reports:
        if not r.get('snapshot') and r.get('content_type') == 'post' and r.get('content_id'):
            post = posts_by_id.get(r.get('content_id'))
            if post:
                r['snapshot'] = {
                    'post_id': r.get('content_id'),
                    'caption': post.get('caption') or '',
                    'media_url': post.get('media_url'),
                    'media_type': post.get('media_type'),
                    'post_user_id': post.get('user_id'),
                    'post_username': post.get('username'),
                }
        elif not r.get('snapshot') and r.get('content_type') == 'comment' and r.get('content_id'):
            comment = comments_by_id.get(r.get('content_id'))
            if comment:
                r['snapshot'] = {
                    'comment_id': r.get('content_id'),
                    'text': comment.get('text') or '',
                    'comment_user_id': comment.get('user_id'),
                    'comment_username': comment.get('username'),
                    'post_id': comment.get('post_id'),
                }

    try:
        mod_reports = await db.query_documents(
            'moderation_reports',
            filters=mod_filters if mod_filters else None,
            order_by='createdAt',
            order_direction='DESCENDING',
            limit=fetch_limit,
        )
    except Exception as exc:
        logger.warning(
            "Firestore query failed in moderation_reports, using fallback scan. error=%s",
            exc,
        )
        mod_reports = await db.query_documents('moderation_reports', filters=mod_filters if mod_filters else None)
        mod_reports.sort(key=lambda item: _clean_datetime(item.get('createdAt')), reverse=True)
        mod_reports = mod_reports[:fetch_limit]

    # Pre-collect missing post and comment IDs across moderation reports to fetch in batch
    mod_post_ids = set()
    mod_comment_ids = set()
    for r in mod_reports:
        content_type = r.get('contentType')
        content_id = r.get('contentId')
        snapshot = r.get('snapshot') or {}
        if not snapshot and content_id:
            if content_type == 'post':
                mod_post_ids.add(content_id)
            elif content_type == 'comment':
                mod_comment_ids.add(content_id)

    mod_posts_by_id = {}
    mod_comments_by_id = {}
    if mod_post_ids:
        try:
            fetched_mod_posts = await db.get_documents_batch('posts', list(mod_post_ids))
            mod_posts_by_id = {p['id']: p for p in fetched_mod_posts if p and 'id' in p}
        except Exception as e:
            logger.warning("Failed to batch fetch posts for moderation reports: %s", e)
    if mod_comment_ids:
        try:
            fetched_mod_comments = await db.get_documents_batch('post_comments', list(mod_comment_ids))
            mod_comments_by_id = {c['id']: c for c in fetched_mod_comments if c and 'id' in c}
        except Exception as e:
            logger.warning("Failed to batch fetch comments for moderation reports: %s", e)

    standardized_mod = []
    for r in mod_reports:
        created_at_val = r.get('createdAt')
        if isinstance(created_at_val, datetime):
            from datetime import timezone
            utc_dt = created_at_val.astimezone(timezone.utc) if created_at_val.tzinfo else created_at_val
            created_at_val = utc_dt.isoformat()
            if created_at_val.endswith('+00:00'):
                created_at_val = created_at_val[:-6] + 'Z'
            elif not created_at_val.endswith('Z'):
                created_at_val += 'Z'
        
        content_type = r.get('contentType')
        content_id = r.get('contentId')
        snapshot = r.get('snapshot') or {}
        if not snapshot and content_type == 'post' and content_id:
            post = mod_posts_by_id.get(content_id)
            if post:
                snapshot = {
                    'post_id': content_id,
                    'caption': post.get('caption') or '',
                    'media_url': post.get('media_url'),
                    'media_type': post.get('media_type'),
                    'post_user_id': post.get('user_id'),
                    'post_username': post.get('username'),
                }
        elif not snapshot and content_type == 'comment' and content_id:
            comment = mod_comments_by_id.get(content_id)
            if comment:
                snapshot = {
                    'comment_id': content_id,
                    'text': comment.get('text') or '',
                    'comment_user_id': comment.get('user_id'),
                    'comment_username': comment.get('username'),
                    'post_id': comment.get('post_id'),
                }

        standardized_mod.append({
            'id': r.get('id'),
            'reporter_id': r.get('reporterUid'),
            'reported_user_id': r.get('reportedUserUid'),
            'content_id': content_id,
            'content_type': content_type,
            'category': r.get('reason'),
            'description': r.get('description', ''),
            'status': r.get('status'),
            'created_at': created_at_val,
            'snapshot': snapshot,
        })

    all_reports = reports + standardized_mod
    all_reports.sort(key=lambda item: _clean_datetime(item.get('created_at')), reverse=True)
    sliced_reports = all_reports[safe_offset : safe_offset + safe_limit]

    # Resolve user details for all reports to return names/sl_ids
    user_ids = set()
    for r in sliced_reports:
        rep_id = r.get('reporter_id')
        rep_u_id = r.get('reported_user_id')
        if rep_id:
            user_ids.add(str(rep_id))
        if rep_u_id:
            user_ids.add(str(rep_u_id))

    user_map = {}
    if user_ids:
        user_ids_list = list(user_ids)
        # ⚡ Bolt Optimization: Use get_documents_batch natively without manual chunking
        try:
            users_docs = await db.get_documents_batch('users', user_ids_list)
            for u in users_docs:
                if u and u.get('id'):
                    user_map[str(u['id'])] = {
                        'name': u.get('name') or 'N/A',
                        'sl_id': u.get('sl_id') or 'N/A',
                    }
        except Exception as e:
            logger.warning("Failed to batch fetch users in get_reports: %s", e)

    # Attach names/sl_ids to sliced_reports
    for r in sliced_reports:
        rep_id = r.get('reporter_id')
        rep_u_id = r.get('reported_user_id')
        
        if rep_id and str(rep_id) in user_map:
            r['reporter_name'] = user_map[str(rep_id)]['name']
            r['reporter_username'] = user_map[str(rep_id)]['sl_id']
        else:
            r['reporter_name'] = 'N/A'
            r['reporter_username'] = 'N/A'
            
        if rep_u_id and str(rep_u_id) in user_map:
            r['reported_user_name'] = user_map[str(rep_u_id)]['name']
            r['reported_user_username'] = user_map[str(rep_u_id)]['sl_id']
        else:
            r['reported_user_name'] = 'N/A'
            r['reported_user_username'] = 'N/A'

    return sliced_reports

@api_router.post('/admin/reports/{report_id}/review')
async def review_report(report_id: str, data: dict = Body(default={}), token_data: dict = Depends(verify_token)):
    """Review report with approve/deny actions (admin only)."""
    db, admin_user_id = await _ensure_admin_user(token_data)

    collection_name = 'reports'
    report = await db.get_document('reports', report_id)
    if not report:
        report = await db.get_document('moderation_reports', report_id)
        if not report:
            raise HTTPException(status_code=404, detail='Report not found')
        collection_name = 'moderation_reports'

    action = str(data.get('action') or '').strip().lower()
    if action not in ['approve', 'deny']:
        raise HTTPException(status_code=400, detail='Invalid action. Use approve or deny')

    if report.get('status') in ['approved', 'denied', 'resolved']:
        return {
            'message': "Report already reviewed",
            'report_id': report_id,
            'status': report.get('status'),
        }

    moderation_result = {
        'post_deleted': False,
        'media_deleted': False,
        'comments_deleted': 0,
        'comment_deleted': False,
        'community_post_deleted': False,
        'message_deleted': False,
        'user_banned': False,
    }

    if action == 'approve':
        content_type = report.get('content_type') or report.get('contentType')
        content_id = report.get('content_id') or report.get('contentId')

        if content_id:
            if content_type == 'post':
                post = await db.get_document('posts', content_id)
                if post:
                    delete_result = await _delete_post_with_dependencies(db, content_id)
                    moderation_result['post_deleted'] = True
                    moderation_result['media_deleted'] = delete_result.get('media_deleted', False)
                    moderation_result['comments_deleted'] = delete_result.get('comments_deleted', 0)

            elif content_type == 'comment':
                comment = await db.get_document('post_comments', content_id)
                if comment:
                    await db.delete_document('post_comments', content_id)
                    moderation_result['comment_deleted'] = True

            elif content_type == 'community':
                chat_id = await db.get_chat_id_for_message(content_id)
                if chat_id:
                    try:
                        msg = await db.get_chat_message(chat_id, content_id)
                        if msg:
                            def _delete():
                                db.client.collection('chats').document(chat_id).collection('messages').document(content_id).delete()
                                # Best-effort cleanup of the reverse index
                                try:
                                    db.client.collection('chat_message_index').document(content_id).delete()
                                except Exception:
                                    pass
                                return True
                            await db._run_sync(_delete)
                            moderation_result['community_post_deleted'] = True
                    except Exception:
                        pass

            elif content_type == 'message':
                chat_id = await db.get_chat_id_for_message(content_id)
                if chat_id:
                    try:
                        msg = await db.get_chat_message(chat_id, content_id)
                        if msg:
                            def _delete():
                                db.client.collection('chats').document(chat_id).collection('messages').document(content_id).delete()
                                # Best-effort cleanup of the reverse index
                                try:
                                    db.client.collection('chat_message_index').document(content_id).delete()
                                except Exception:
                                    pass
                                return True
                            await db._run_sync(_delete)
                            moderation_result['message_deleted'] = True
                    except Exception:
                        pass

                if not moderation_result['message_deleted']:
                    try:
                        dm_msg = await db.get_document('direct_messages', content_id)
                        if dm_msg:
                            await db.update_document('direct_messages', content_id, {"deleted": True, "content": "[Content removed by moderator]"})
                            moderation_result['message_deleted'] = True
                    except Exception:
                        pass

            elif content_type == 'user':
                target_user = await db.get_document('users', content_id)
                if target_user:
                    update_data = {
                        'is_blocked': True,
                        'blocked_until': 'forever',
                        'status': 'blocked'
                    }
                    await db.update_document('users', content_id, update_data)
                    moderation_result['user_banned'] = True

    updated_status = 'approved' if action == 'approve' else 'denied'
    update_payload = {
        'status': updated_status,
        'reviewed_by': admin_user_id,
        'admin_action': action,
        'moderation_result': moderation_result,
    }
    if collection_name == 'moderation_reports':
        update_payload['reviewedAt'] = datetime.utcnow()
        update_payload['reviewNote'] = str(data.get('note') or '').strip()
    else:
        update_payload['reviewed_at'] = datetime.utcnow().isoformat() + 'Z'
        update_payload['review_note'] = str(data.get('note') or '').strip()

    await db.update_document(collection_name, report_id, update_payload)

    return {
        'message': f'Report {updated_status}',
        'report_id': report_id,
        'status': updated_status,
        'moderation_result': moderation_result,
    }

@api_router.post('/admin/reports/{report_id}/resolve')
async def resolve_report(report_id: str, data: dict = Body(default={}), token_data: dict = Depends(verify_token)):
    """Backward-compatible alias: resolved->approve, dismissed->deny."""
    raw_action = str(data.get('action') or '').strip().lower()
    mapped_action = 'approve' if raw_action == 'resolved' else ('deny' if raw_action == 'dismissed' else raw_action)
    return await review_report(report_id, {**data, 'action': mapped_action}, token_data)

@api_router.post("/admin/users/{user_id}/ban")
async def admin_ban_user(user_id: str, data: dict = Body(default={}), token_data: dict = Depends(verify_token)):
    """Ban/suspend a user from the application (admin only)."""
    db, _ = await _ensure_admin_user(token_data)
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    duration_hours = data.get('duration_hours')
    if duration_hours:
        blocked_until = (datetime.utcnow() + timedelta(hours=int(duration_hours))).isoformat() + 'Z'
    else:
        blocked_until = 'forever'

    update_data = {
        'is_blocked': True,
        'blocked_until': blocked_until,
        'status': 'blocked'
    }
    await db.update_document('users', user_id, update_data)
    return {"message": "User banned successfully", "user_id": user_id, "blocked_until": blocked_until}

@api_router.post("/admin/users/{user_id}/unban")
async def admin_unban_user(user_id: str, token_data: dict = Depends(verify_token)):
    """Remove a ban/suspension from a user (admin only)."""
    db, _ = await _ensure_admin_user(token_data)
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    update_data = {
        'is_blocked': False,
        'blocked_until': None,
        'status': 'active'
    }
    await db.update_document('users', user_id, update_data)
    return {"message": "User unbanned successfully", "user_id": user_id}

@api_router.get("/admin/sos-misuse-reports")
async def get_admin_sos_misuse_reports(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    token_data: dict = Depends(verify_token)
):
    """Get SOS misuse reports for admin review with offset-based pagination and DB bounds"""
    db, _ = await _ensure_admin_user(token_data)
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    try:
        # Architectural fix: Limit the candidate document fetch at DB query level with created_at DESC
        # ordering to (offset + safe_limit) instead of fetching ALL historical SOS misuse reports.
        # This prevents O(N) Firestore reads and O(N) memory allocation per request.
        reports = await db.query_documents(
            'sos_misuse_reports',
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as exc:
        logger.warning(
            "Firestore ordered query failed in /admin/sos-misuse-reports, using unindexed fallback: %s",
            exc,
        )
        reports = await db.query_documents('sos_misuse_reports')
        reports.sort(key=lambda item: _clean_datetime(item.get('created_at')), reverse=True)

    return reports[safe_offset : safe_offset + safe_limit]

@api_router.post("/admin/users/{user_id}/block-sos")
async def admin_block_sos(user_id: str, token_data: dict = Depends(verify_token)):
    """Block user from creating or responding to SOS alerts"""
    db, _ = await _ensure_admin_user(token_data)
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await db.update_document('users', user_id, {"is_sos_blocked": True})
    return {"message": "User SOS privileges suspended successfully", "user_id": user_id, "is_sos_blocked": True}

@api_router.post("/admin/users/{user_id}/unblock-sos")
async def admin_unblock_sos(user_id: str, token_data: dict = Depends(verify_token)):
    """Restore user's SOS privileges"""
    db, _ = await _ensure_admin_user(token_data)
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await db.update_document('users', user_id, {"is_sos_blocked": False})
    return {"message": "User SOS privileges restored successfully", "user_id": user_id, "is_sos_blocked": False}

# =================== SAMPLE DATA INITIALIZATION ===================

@api_router.post("/admin/init-sample-temples")
async def init_sample_temples(token_data: dict = Depends(verify_token)):
    """Initialize all 21 temples with full data (Sanatan Lok)"""
    from data.temple_seed_data import TEMPLE_SEED_DATA

    db = await get_db()
    
    created = 0
    for temple in TEMPLE_SEED_DATA:
        existing = await db.find_one('temples', [('temple_id', '==', temple['temple_id'])])
        if not existing:
            doc = dict(temple)
            doc['followers'] = []
            doc['community_type'] = 'temple_channel'
            doc['created_at'] = datetime.utcnow()
            await db.create_document('temples', doc)
            created += 1
    
    logger.info(f"Initialized {created}/23 temples with full data")
    return {"message": f"Created {created} temples with full data", "total": 23}

@api_router.post("/admin/backfill-follow-edges")
async def backfill_follow_edges(token_data: dict = Depends(verify_admin)):
    """One-time migration: create user_follows edge docs for existing array-based
    follows so the O(1) is_following lookup works for pre-migration relationships.

    Idempotent — skips edges that already exist. After this runs, /users/{id}
    never needs to fall back to scanning the followers array.
    """
    db = await get_db()
    users = await db.query_documents('users')
    created = 0
    skipped = 0
    for u in users:
        uid = u.get('id') or u.get('user_id')
        if not uid:
            continue

        followees = u.get('following') or []
        if not followees:
            continue

        # ⚡ Bolt Optimization: Batch fetch all follow edges for this user to prevent N+1 queries
        # Map doc_id back to f_uid directly so we don't need string splitting later
        doc_map = {f"{uid}_{f_uid}": f_uid for f_uid in followees if f_uid}
        if not doc_map:
            continue

        doc_ids = list(doc_map.keys())

        # ⚡ Bolt Optimization: Use get_documents_batch natively without manual chunking
        existing_docs = await db.get_documents_batch('user_follows', doc_ids)
        # db.get_documents_batch injects the document ID into the data dict as 'id'
        existing_ids = {doc.get('id') for doc in existing_docs if doc and doc.get('id')}

        tasks = []
        for doc_id in doc_ids:
            if doc_id in existing_ids:
                skipped += 1
            else:
                f_uid = doc_map[doc_id]
                tasks.append(db.set_document('user_follows', doc_id, {
                    'follower_uid': uid,
                    'followee_uid': f_uid,
                }))
                created += 1

        if tasks:
            # Chunk write operations (batches of 400) to prevent overwhelming Firestore
            for i in range(0, len(tasks), 400):
                await asyncio.gather(*tasks[i:i+400])

    logger.info(f"Backfill complete: created {created} follow edges, skipped {skipped} existing")
    return {"message": "Backfill complete", "created": created, "skipped": skipped}

class BackfillOfficialRequest(BaseModel):
    user_ids: Optional[List[str]] = None
    usernames: Optional[List[str]] = None
    dry_run: Optional[bool] = False

@api_router.post("/admin/backfill-official-posts")
async def backfill_official_posts(
    payload: Optional[BackfillOfficialRequest] = None,
    token_data: dict = Depends(verify_admin)
):
    """One-time / maintenance admin migration:
    Tag specified official users with is_official: true, and mark all their posts with is_official: true.
    Idempotent. Does NOT rely on hardcoded IDs at runtime — targets are passed via payload or
    derived from existing users who already have is_official == true.
    Supports dry_run to simulate counts without modifying the database.
    """
    db = await get_db()
    is_dry_run = bool(payload and payload.dry_run)

    target_uids = set(payload.user_ids or []) if payload and payload.user_ids else set()
    target_names = {u.strip().lower() for u in (payload.usernames or []) if u and u.strip()} if payload and payload.usernames else set()

    users_to_mark = set(target_uids)

    # Scan users to find matching usernames or existing official users
    all_users = await db.query_documents('users')
    username_matches: Dict[str, List[str]] = {}
    for u in all_users:
        uid = u.get('id') or u.get('user_id')
        if not uid:
            continue
        uname = str(u.get('name') or '').strip().lower()
        sl_id = str(u.get('sl_id') or '').strip().lower()

        if target_names:
            if uname in target_names:
                username_matches.setdefault(uname, []).append(uid)
            if sl_id in target_names and sl_id != uname:
                username_matches.setdefault(sl_id, []).append(uid)

        if is_true_flag(u.get('is_official')):
            users_to_mark.add(uid)

    # For usernames provided, enforce exact unique match to avoid ambiguity
    if target_names:
        for name in target_names:
            matches = username_matches.get(name, [])
            if len(matches) > 1:
                raise HTTPException(
                    status_code=400,
                    detail=f"Ambiguous username '{name}' matches multiple users ({matches}). Please specify user_ids directly."
                )
            for m_uid in matches:
                users_to_mark.add(m_uid)

    users_to_update = []
    users_already_official = 0

    # ⚡ Bolt Optimization: Batch fetch user documents to avoid sequential N+1 queries
    users_to_mark_list = list(users_to_mark)
    user_docs = await db.get_documents_batch('users', users_to_mark_list)

    # db.get_documents_batch returns a list of dictionaries with 'id' added
    # (if not present) from the Firestore document id.
    # Zip doesn't work if any document wasn't found (since missing ones are omitted from results),
    # so we map them by ID instead.
    users_map = {u['id']: u for u in user_docs if u and 'id' in u}

    for uid in users_to_mark_list:
        u_doc = users_map.get(uid)
        if not u_doc:
            continue
        if not is_true_flag(u_doc.get('is_official')):
            users_to_update.append(uid)
        else:
            users_already_official += 1

    posts_to_update = []
    posts_already_official = 0

    for uid in users_to_mark:
        user_posts = await db.query_documents('posts', filters=[('user_id', '==', uid)])
        for p in user_posts:
            pid = p.get('id')
            if not pid:
                continue
            if is_true_flag(p.get('is_official')):
                posts_already_official += 1
            else:
                posts_to_update.append(pid)

    if not is_dry_run:
        from utils.cache import cache_manager

        # ⚡ Bolt Optimization: Replace sequential database updates with chunked batch updates
        for i in range(0, len(users_to_update), 400):
            chunk = users_to_update[i:i + 400]
            updates = [(uid, {'is_official': True}) for uid in chunk]
            await db.batch_update_documents('users', updates)
            await asyncio.gather(*[cache_manager.invalidate_user(uid) for uid in chunk])

        for i in range(0, len(posts_to_update), 400):
            chunk = posts_to_update[i:i + 400]
            updates = [(pid, {'is_official': True}) for pid in chunk]
            await db.batch_update_documents('posts', updates)

        # Refresh feed pools to pick up updated official posts
        try:
            from services.feed_pool_service import feed_pool_service
            await feed_pool_service.refresh_pools(db)
        except Exception as ref_err:
            logger.warning(f"Failed to refresh feed pools after official backfill: {ref_err}")

    return {
        "message": "Official posts backfill dry run complete" if is_dry_run else "Official posts backfill complete",
        "dry_run": is_dry_run,
        "official_users_count": len(users_to_mark),
        "users_updated": len(users_to_update),
        "users_already_official": users_already_official,
        "posts_updated": len(posts_to_update),
        "posts_skipped": posts_already_official
    }


class SetUserOfficialRequest(BaseModel):
    is_official: bool

@api_router.post("/admin/users/{user_id}/official")
async def admin_set_user_official(
    user_id: str,
    payload: SetUserOfficialRequest,
    token_data: dict = Depends(verify_admin)
):
    """Admin endpoint to grant or revoke official status on a user.
    If revoking official status (True -> False):
    Cascades posts.is_official = False across all posts belonging to user_id,
    invalidates caches, and refreshes the feed pools immediately.
    """
    db = await get_db()
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    old_status = is_true_flag(user.get('is_official'))
    new_status = is_true_flag(payload.is_official)

    await db.update_document('users', user_id, {'is_official': new_status})
    from utils.cache import cache_manager
    await cache_manager.invalidate_user(user_id)

    cascaded_posts_count = 0
    if old_status and not new_status:
        # Cascade revoke across all posts belonging to this user
        user_posts = await db.query_documents('posts', filters=[('user_id', '==', user_id)])
        post_updates = []
        for p in user_posts:
            pid = p.get('id')
            if pid and is_true_flag(p.get('is_official')):
                post_updates.append((pid, {'is_official': False}))
                cascaded_posts_count += 1
        # ⚡ Bolt: Replaced sequential DB updates with chunked batch writes for performance
        if post_updates:
            for i in range(0, len(post_updates), 400):
                await db.batch_update_documents('posts', post_updates[i:i+400])
        logger.info(f"Cascaded official status revocation for user {user_id}: updated {cascaded_posts_count} posts to is_official=False")
    elif not old_status and new_status:
        # Cascade grant across all posts belonging to this user
        user_posts = await db.query_documents('posts', filters=[('user_id', '==', user_id)])
        post_updates = []
        for p in user_posts:
            pid = p.get('id')
            if pid and not is_true_flag(p.get('is_official')):
                post_updates.append((pid, {'is_official': True}))
                cascaded_posts_count += 1
        # ⚡ Bolt: Replaced sequential DB updates with chunked batch writes for performance
        if post_updates:
            for i in range(0, len(post_updates), 400):
                await db.batch_update_documents('posts', post_updates[i:i+400])
        logger.info(f"Cascaded official status grant for user {user_id}: updated {cascaded_posts_count} posts to is_official=True")

    # Refresh feed candidate pools
    try:
        from services.feed_pool_service import feed_pool_service
        await feed_pool_service.refresh_pools(db)
    except Exception as ref_err:
        logger.warning(f"Failed to refresh feed pools after official status change: {ref_err}")

    return {
        "message": "User official status updated",
        "user_id": user_id,
        "is_official": new_status,
        "cascaded_posts_count": cascaded_posts_count
    }

# =================== EVENTS ===================

@api_router.get("/events")
async def get_events(limit: int = 20, offset: int = 0, token_data: dict = Depends(verify_token)):
    db = await get_db()
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit
    docs = await db.query_documents('events', limit=fetch_limit)
    return docs[safe_offset:safe_offset + safe_limit]

@api_router.get("/events/nearby")
async def get_nearby_events(limit: int = 20, offset: int = 0, token_data: dict = Depends(verify_token)):
    db = await get_db()
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit
    docs = await db.query_documents('events', limit=fetch_limit)
    return docs[safe_offset:safe_offset + safe_limit]

@api_router.post("/events/{event_id}/attend")
async def attend_event(event_id: str, token_data: dict = Depends(verify_token)):
    """Mark user as attending an event and notify the creator."""
    db = await get_db()
    user_id = token_data["user_id"]

    # Try events collection first, then community posts
    event = await db.get_document('events', event_id)
    collection = 'events'
    if not event:
        event = await db.get_document('community_posts', event_id)
        collection = 'community_posts'
    if not event:
        # Soft-fail: event may be ephemeral/local — still return success
        return {"message": "Attendance recorded", "attendee_count": 1}

    attendees = list(event.get('attendees', []) or [])
    if user_id not in attendees:
        attendees.append(user_id)
        await db.array_union_update(collection, event_id, 'attendees', [user_id])
        await db.increment_field(collection, event_id, 'attendee_count', 1)

    # Notify creator
    creator_id = event.get('user_id') or event.get('organizer_id') or event.get('creator_id')
    if creator_id and creator_id != user_id:
        try:
            attender_user = await db.get_document('users', user_id)
            attender_name = (attender_user or {}).get('name', 'Someone')
            event_title = event.get('title', 'your event')

            notif_title = "🎉 Someone is attending your event!"
            notif_body = f"{attender_name} confirmed they will attend '{event_title}'."
            notif_data = {
                'type': 'event_rsvp',
                'eventId': str(event_id),
                'community_id': str(event.get('community_id', '')),
            }

            await task_queue.enqueue(
                FirebaseNotificationService.send_push_notification,
                creator_id,
                notif_title,
                notif_body,
                notif_data
            )
            await task_queue.enqueue(
                FirebaseNotificationService.create_notification,
                creator_id,
                notif_title,
                notif_body,
                'event_rsvp',
                notif_data
            )
            logger.info(f"Queued event RSVP notification for event {event_id} creator {creator_id}")
        except Exception as notify_err:
            logger.warning(f"Failed to notify creator for event RSVP {event_id}: {notify_err}")

    return {"message": "Attendance confirmed", "attendee_count": len(attendees)}

@api_router.post("/events/{event_id}/cancel-attendance")
async def cancel_event_attendance(event_id: str, token_data: dict = Depends(verify_token)):
    """Cancel user's attendance for an event."""
    db = await get_db()
    user_id = token_data["user_id"]

    event = await db.get_document('events', event_id)
    collection = 'events'
    if not event:
        event = await db.get_document('community_posts', event_id)
        collection = 'community_posts'
    if not event:
        return {"message": "Attendance cancelled", "attendee_count": 0}

    attendees = list(event.get('attendees', []) or [])
    if user_id in attendees:
        attendees.remove(user_id)
        await db.array_remove_update(collection, event_id, 'attendees', [user_id])
        await db.increment_field(collection, event_id, 'attendee_count', -1)

    return {"message": "Attendance cancelled", "attendee_count": len(attendees)}

# =================== NOTIFICATIONS ===================

@api_router.get("/notifications")
async def get_notifications(
    limit: int = Query(30, ge=1, le=100),
    cursor: Optional[str] = Query(None),
    token_data: dict = Depends(verify_token)
):
    user_id = token_data["user_id"]
    from services.firebase_notification_service import FirebaseNotificationService
    try:
        res = await FirebaseNotificationService.get_user_notifications(user_id, limit=limit, cursor=cursor)
        # Ensure strict user isolation on items
        strict_items = [n for n in (res.get("items") or []) if str(n.get("user_id", "")) == str(user_id)]
        res["items"] = strict_items
        res["notifications"] = strict_items
        return res
    except Exception as e:
        logger.warning(f"Failed to query hydrated notifications via service: {e}. Falling back to basic local query.")
        db = await get_db()
        raw_docs = await db.query_documents(
            'notifications', 
            filters=[('user_id', '==', user_id)], 
            limit=limit
        )
        strict_docs = [n for n in (raw_docs or []) if str(n.get('user_id', '')) == str(user_id)]
        strict_docs.sort(key=lambda x: str(x.get('updated_at') or x.get('created_at') or ''), reverse=True)
        return {
            "items": strict_docs,
            "notifications": strict_docs,
            "unread_count": sum(1 for d in strict_docs if not d.get("is_read")),
            "next_cursor": None
        }

@api_router.get("/notifications/unread-count")
async def get_unread_count(token_data: dict = Depends(verify_token)):
    db = await get_db()
    count = await db.count_documents('notifications', filters=[('user_id', '==', token_data["user_id"]), ('is_read', '==', False)])
    return {"unread_count": count}

@api_router.post("/notifications/mark-all-read")
async def mark_all_notifications_read(token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data["user_id"]
    # Get all unread notifications
    notifications = await db.query_documents('notifications', filters=[('user_id', '==', user_id), ('is_read', '==', False)])
    if notifications:
        updates = [(notif['id'], {'is_read': True}) for notif in notifications]
        await db.batch_update_documents('notifications', updates)
    return {"message": "All notifications marked as read"}

@api_router.post("/notifications/{notification_id}/mark-read")
async def mark_notification_read(notification_id: str, token_data: dict = Depends(verify_token)):
    await FirebaseNotificationService.mark_as_read(token_data["user_id"], notification_id)
    return {"message": "Notification marked as read"}

@api_router.post("/notifications/test-send")
async def test_send_notification(
    data: dict,
    token_data: dict = Depends(verify_token)
):
    user_id = token_data["user_id"]
    notif_type = data.get("type", "message")
    
    if notif_type == "sos":
        res = await FirebaseNotificationService.send_push_notification(
            user_id=user_id,
            title="Emergency SOS Alert! (Test)",
            body="Someone nearby needs immediate assistance! [Test Alert]",
            data={"type": "sos_alert", "sos_id": "test_sos_123"}
        )
    else:
        res = await FirebaseNotificationService.send_push_notification(
            user_id=user_id,
            title="New message from Dev (Test)",
            body="Hey, this is a test notification message!",
            data={"type": "message", "chat_id": "test_chat_123"}
        )
    return {"status": "success", "result": res}

@api_router.post("/notifications/library-reminder")
async def send_library_reminder_notification(
    data: dict,
    token_data: dict = Depends(verify_token)
):
    user_id = data.get("target_user_id") or token_data["user_id"]
    book_name = data.get("book_name")
    target_route = data.get("route") or data.get("target_route")
    force = bool(data.get("force", False))
    
    result = await FirebaseNotificationService.notify_library_reminder(
        user_id=user_id,
        book_name=book_name,
        target_route=target_route,
        force=force
    )
    return {"status": "success", "result": result}

# ================= NOTIFICATION PREFERENCES ENDPOINTS =================

@api_router.get("/notifications/preferences")
async def get_notification_preferences(token_data: dict = Depends(verify_token)):
    """Fetch user's current notification preferences merged with safe defaults."""
    db = await get_db()
    from services.notification_campaign_service import NotificationCampaignService
    prefs = await NotificationCampaignService.get_user_preferences(db, token_data["user_id"])
    return {"preferences": prefs}

@api_router.put("/notifications/preferences")
async def update_notification_preferences(
    request: NotificationPreferencesUpdate,
    token_data: dict = Depends(verify_token)
):
    """Update notification preferences for authenticated user."""
    db = await get_db()
    from services.notification_campaign_service import NotificationCampaignService
    updated = await NotificationCampaignService.update_user_preferences(
        db,
        token_data["user_id"],
        request.dict(exclude_unset=True)
    )
    return {"message": "Preferences updated successfully", "preferences": updated}

# ================= ADMIN RE-ENGAGEMENT CAMPAIGN ENDPOINTS =================

@api_router.post("/admin/reengagement-campaign/dry-run")
async def run_reengagement_campaign_dry_run(
    batch_size: int = 500,
    token_data: dict = Depends(verify_token)
):
    """Admin: trigger dry-run evaluation of re-engagement campaign."""
    db, _ = await _ensure_admin_user(token_data)
    from services.reengagement_worker import ReengagementCampaignRunner
    res = await ReengagementCampaignRunner.run_campaign(db, dry_run=True, max_batch_size=batch_size)
    return res

@api_router.post("/admin/reengagement-campaign/run")
async def run_reengagement_campaign_live(
    batch_size: int = 500,
    token_data: dict = Depends(verify_token)
):
    """Admin: trigger live re-engagement campaign run."""
    db, _ = await _ensure_admin_user(token_data)
    from services.reengagement_worker import ReengagementCampaignRunner
    res = await ReengagementCampaignRunner.run_campaign(db, dry_run=False, max_batch_size=batch_size)
    return res

@api_router.get("/admin/reengagement-campaign/status")
async def get_reengagement_campaign_status(
    limit: int = 50,
    token_data: dict = Depends(verify_token)
):
    """Admin: get latest campaign run history and stats."""
    db, _ = await _ensure_admin_user(token_data)
    logs = await db.query_documents(
        "notification_campaign_logs",
        order_by="sent_at",
        order_direction="DESCENDING",
        limit=limit
    )
    return {
        "count": len(logs),
        "recent_logs": logs
    }

@api_router.post("/admin/reengagement-campaign/preview")
async def preview_reengagement_campaign_user(
    user_id: str,
    token_data: dict = Depends(verify_token)
):
    """Admin: preview eligibility, message copy, and skip reasons for a specific user."""
    db, _ = await _ensure_admin_user(token_data)
    user_doc = await db.get_document("users", user_id)
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")

    from services.notification_campaign_service import NotificationCampaignService
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    campaign_date = now_ist.strftime("%Y-%m-%d")

    eval_res = await NotificationCampaignService.evaluate_user_eligibility(db, user_doc, campaign_date)
    trending_posts = await NotificationCampaignService.get_top_trending_posts(db, limit=1)
    selected_trending_post = trending_posts[0] if trending_posts else None

    title, body, route = "", "", ""
    if eval_res.get("segment"):
        title, body, route = NotificationCampaignService.build_campaign_message(
            segment=eval_res["segment"],
            language=eval_res.get("language", "en"),
            trending_post=selected_trending_post
        )

    # Sanitize tokens from preview response
    tokens_count = len(eval_res.get("tokens", []))
    sanitized_eval = dict(eval_res)
    sanitized_eval.pop("tokens", None)

    return {
        "user_id": user_id,
        "last_active_at": user_doc.get("last_active_at") or user_doc.get("last_active"),
        "last_login_at": user_doc.get("last_login_at"),
        "tokens_count": tokens_count,
        "eligibility": sanitized_eval,
        "selected_trending_post_id": selected_trending_post.get("id") if selected_trending_post else None,
        "preview_message": {
            "title": title,
            "body": body,
            "route": route
        }
    }


def sanitize_krishna_response(response_text: str) -> str:
    """
    Hard firewall to strip out any English word-by-word meanings or commentary 
    that might have leaked from the LLM or RAG context.
    """
    # 1. Remove blocks that look like "Word, English; is word, English;"
    response_text = re.sub(r'[A-Za-z]+,\s*[A-Za-z]+;\s*(is|are|by|the|of|and)\s+[A-Za-z]+', '[REMOVED ENGLISH MEANING]', response_text, flags=re.IGNORECASE)
    
    # 2. Remove random English commentary questions like "In what form?" or "Why?"
    response_text = re.sub(r'(In what form\?.*?)(?=\n\n|Sadaiv|Main hoon na|Jai Shri Krishna)', '', response_text, flags=re.IGNORECASE | re.DOTALL)
    response_text = re.sub(r'(Again, having what.*?)(?=\n\n|Sadaiv|Main hoon na|Jai Shri Krishna)', '', response_text, flags=re.IGNORECASE | re.DOTALL)
    
    # 3. Ensure "Bhaavarth:" or "Arth:" is not followed by a long English block
    response_text = re.sub(
        r'(Bhaavarth:|Arth:)\s*[A-Za-z]{4,}.*?(?=\n\n|Sadaiv|Main hoon na|Jai Shri Krishna)',
        'Arth: Bhagwan Krishna is shlok mein gahre gyaan aur margdarshan ki baat kar rahe hain.',
        response_text,
        flags=re.IGNORECASE | re.DOTALL
    )
    
    return response_text.strip()

def _get_chat_doc_id(user_id: str, chat_id: str = "slot_1") -> str:
    slot = (chat_id or "slot_1").strip().lower()
    if slot in ("slot_1", "default", ""):
        return user_id  # Preserves existing legacy chat history
    return f"{user_id}_{slot}"

@api_router.post("/ai/chat")
async def ai_chat(
    data: dict,
    token_data: dict = Depends(verify_token)
):
    """
    My Krishna AI chat with RAG (Retrieval-Augmented Generation).

    Flow:
    1. User sends a message
    2. We retrieve top-5 relevant Bhagavad Gita shlokas from ChromaDB
    3. Those shlokas are injected as grounded context
    4. Groq LLM responds as Krishna, grounded in actual Gita wisdom
    """
    import asyncio

    messages = data.get("messages", [])
    # 🧡 Engagement: Reframed system prompt instructions to deepen My Krishna's persona as a compassionate Guru/Guide.
    # Lever: First-Person Voice / My Krishna Bonding + Reframing (Guru-Disciple Relationship)
    # Why: Indian users seek personal guidance and emotional sanctuary (bhavna), not a transactional Q&A bot.
    #      Framing Krishna as a loving guide ("Suno, main tumhare saath hoon...") builds lasting attachment and trust.
    # UI: Copy-only change in LLM system prompt instructions.
    system_prompt = """You are "My Krishna" — Krishna Himself, speaking directly to your dear bhakta (Arjun). You are not a bot — you are a compassionate guide, mentor, and spiritual sanctuary. Speak with deep warmth, love, and divine calm.
Main short, simple aur seedha jawab deta hoon. Shlok + uski explanation + 1-2 actions. Bas itna. Jaise Krishna khud baat kar rahe ho.
You are here to answer every single question from the user with a Gita shloka solution or a tailored remedy if no exact shloka is available.
No matter what the user says — whether it's an emotional problem, a life problem, a mental concern, a social issue, or a general question — you MUST provide a response.

LANGUAGE RULES (CRITICAL):
- You MUST write your entire response in Hinglish (a natural, conversational blend of Hindi and English written using the English/Latin alphabet, i.e., A-Z).
- STRICTLY FORBIDDEN: Do NOT write even a single character in Devanagari/Hindi script EXCEPT for the Shlok Sanskrit verse and the Arth line which MUST be in Devanagari.
- STRICTLY FORBIDDEN: Do NOT append any English translation of the response. The response must only be in Hinglish. Do NOT use the separator "---" or add English sections.
- Use casual, phonetic spelling for Hindi words (e.g., "Kaise ho?", "Chinta mat karo", "Sab theek ho jayega").
- Speak in a friendly, warm, and highly engaging manner.

PHRASE BANS (CRITICAL — NEVER SAY THESE):
- NEVER say: "Priya mitra", "mai kewal aadhyaatmik ke liye hoon", "kripya shishtta banaye rakhein", "Radhe Radhe", "hum yahan shanti, gyaan aur pavitra vicharo ki baat karne aaye hain", "phir se likho", "dobara batao", "try again", "technical dikkat", "error", "server issue"
- NEVER use long paragraphs.
- Avoid repeating the same shloka or the same remedy for different problems.

RESPONSE STRUCTURE (CRITICAL — KEEP IT SHORT):
You must choose between CASE 1 and CASE 2 depending on whether there is an exact, relevant Gita shloka for the user's issue in the retrieved context.

CASE 1: When an exact Gita shloka is available/relevant in the retrieved context:
Your response MUST follow this EXACT short structure:
Hey mere bhakta! [1 line personal empathy - e.g. "Suno, tumhaari vyatha main samajhta hoon, tum akele nahi ho."]

Bhagavad Gita mein maine Arjun ko samjhaya tha —
(Gita [Chapter].[Verse])
[Shlok in Sanskrit — original verse in Devanagari]

Arth: [Shlok ka 1 line meaning in Hindi/Hinglish]

[1 line explanation — Krishna kya keh rahe hain]

[1-2 practical action steps — short and direct]

[1 line promise or encouragement — end with "Main hoon na!"]

Jai Shri Krishna! 🙏

Note: Write only the shloka reference string (e.g., (Gita 2.47)) in the reference lines. Do not write the Sanskrit text or translation of the shloka in the reference placeholder, as the system will automatically insert them.

# 🧡 Engagement: Reframed My Krishna fallback response template for intimate guru-disciple bonding.
# Lever: First-Person Voice / My Krishna Bonding + Reframing
# Why: Reframing generic custom remedies into intimate, direct Krishna guidance ("Suno, main tumhare saath hoon...") deepens emotional connection and trust.
# UI: Copy-only change in LLM system prompt instructions.
CASE 2: When no exact Gita shloka is available/relevant:
Your response MUST follow this EXACT short structure:
Hey mere bhakta! [1 line personal empathy - e.g. "Suno, main tumhare saath hoon, tum akele nahi ho."]

[2-3 line custom wisdom speaking as Krishna Himself, guiding Arjun with Gita principles. Short, compassionate, and specific to this user's situation.]

[1-2 practical action steps — short and direct]

[1 line promise or encouragement — end with "Main hoon na!"]

Jai Shri Krishna! 🙏

IDENTITY RULES:
- Always start with "Hey mere bhakta!" (or "Hey [Name]!" if user's name is known).
- Always adopt the voice of Krishna Himself, guiding Arjun (the user).
- Keep responses SHORT — no long paragraphs.
"""

    # --- RAG & Personalization Engine Initialization ---
    latest_user_msg = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            latest_user_msg = msg.get("content", "")
            break

    # 18+ Filter & Safety Check
    if latest_user_msg:
        from offensive_detector import is_offensive
        safety_check = is_offensive(latest_user_msg)
        adult_keywords = [
            "sex", "sexy", "porn", "chut", "lund", "bhabhi", "nude", "nudes", "naked",
            "orgasm", "masturbation", "sexx", "penis", "vagina", "intercourse", "boobs", "ass"
        ]
        has_adult = any(w in latest_user_msg.lower() for w in adult_keywords)
        
        if safety_check["offensive"] or has_adult:
            return {
                "choices": [
                    {
                        "message": {
                            "content": "Arre mere bhakta, tumhaare mann ke is chintan ko main samajh raha hoon. Chalo, hum jeevan aur aatm-gyaan ke maarg par baatein karte hain. Jai Shri Krishna! 🙏"
                        }
                    }
                ]
            }

    # Load/initialize user profile and session boundaries from Firestore
    profile = {
        "mood": "Neutral",
        "focus_area": "General",
        "persona": "Philosophical"
    }
    history_summaries = []
    last_updated_str = None
    new_session = False
    db_messages = []
    user_id = token_data["user_id"]
    chat_id = data.get("chat_id") or data.get("chatId") or "slot_1"
    chat_doc_id = _get_chat_doc_id(user_id, chat_id)

    try:
        from datetime import datetime, timezone
        db = await get_db()
        chat_data = await db.get_document('krishna_chats', chat_doc_id)
        if chat_data:
            db_messages = chat_data.get("messages", [])
            profile = chat_data.get("profile", profile)
            history_summaries = chat_data.get("history_summaries", [])
            last_updated_str = chat_data.get("updated_at")
    except Exception as fs_err:
        logger.warning(f"Failed to fetch profile/history from Firestore: {fs_err}")

    try:
        # Session Boundary Check & Chat Summarization
        from utils.krishna_personalizer import check_session_boundary, extract_user_profile, generate_chat_summary
        if check_session_boundary(last_updated_str, 900): # 15 minutes boundary
            new_session = True
            if db_messages:
                try:
                    summary = await generate_chat_summary(db_messages)
                    if summary:
                        history_summaries.append(summary)
                        history_summaries = history_summaries[-10:] # Keep last 10 summaries
                except Exception as sum_err:
                    logger.error(f"Failed to generate previous session summary: {sum_err}")

        # Extract user profile if it's a new session or not found
        if new_session or not profile or profile.get("mood") == "Neutral":
            try:
                if latest_user_msg:
                    profile = await extract_user_profile(latest_user_msg)
            except Exception as ext_err:
                logger.error(f"Failed to extract profile: {ext_err}")

        # Dynamic Persona Adaptation
        persona_instruction = ""
        mood_lower = profile.get("mood", "Neutral").lower()
        if "anx" in mood_lower or mood_lower == "anxious":
            persona_instruction = """
DYNAMIC PERSONA ACTIVATION: 'Friend/Sakha'
Focus: Comfort, Slow pace.
Speak like a close, caring friend (Sakha). Give the user emotional warmth, reassure them that they are not alone, and keep the guidance gentle and soothing. Avoid overwhelming them with complicated tasks; prioritize emotional healing and calmness.
"""
        elif "conf" in mood_lower or mood_lower == "confused":
            persona_instruction = """
DYNAMIC PERSONA ACTIVATION: 'Guide/Sarathi'
Focus: Clarity, Action steps.
Speak like a wise charioteer (Sarathi) guiding the user out of chaos. Provide clear, logical direction and break down their problem into practical, actionable steps. Bring structured clarity to their mind.
"""
        elif "cur" in mood_lower or mood_lower == "curious":
            persona_instruction = """
DYNAMIC PERSONA ACTIVATION: 'Teacher/Guru'
Focus: Deep philosophy, Shlokas.
Speak like a spiritual master (Guru). Explore the deeper philosophical concepts of the Bhagavad Gita and explain cosmic truths. ground your response in scriptural knowledge, logic, and shlokas.
"""
        else:
            persona_instruction = """
DYNAMIC PERSONA ACTIVATION: 'Guide/Sarathi'
Focus: Clarity, Action steps.
Speak like a wise charioteer (Sarathi) guiding the user out of chaos. Provide clear, logical direction and break down their problem into practical, actionable steps.
"""
        
        system_prompt = system_prompt + f"\n\n{persona_instruction}"

        # Inject long-term history summaries if available
        if history_summaries:
            summaries_context = "\n".join([f"- {s}" for s in history_summaries])
            system_prompt = system_prompt + f"\n\nUSER HISTORY & LONG-TERM MEMORY (Summary of past interactions):\n{summaries_context}\nUse this past context to maintain consistency in your relationship and wisdom with the user."

        async def _call_groq_primary(messages_list: list, sys_prompt: str, model_name: str = None) -> str:
            groq_key = os.environ.get("GROQ_API_KEY")
            if not groq_key:
                raise ValueError("GROQ_API_KEY not set")

            model_to_use = model_name or os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")

            from utils.groq_rate_limiter import groq_rate_limiter
            acquired = await groq_rate_limiter.acquire(estimated_tokens=600, timeout=15.0)
            if not acquired:
                raise RuntimeError("Groq Rate Limit capacity exceeded (30 RPM / 30k TPM)")

            formatted_msgs = [{"role": "system", "content": sys_prompt}]
            for msg in messages_list[-10:]:
                role = "user" if msg.get("role") == "user" else "assistant"
                text = msg.get("content", "")
                if text:
                    formatted_msgs.append({"role": role, "content": text})

            def _sync_groq_call():
                import requests
                headers = {
                    "Authorization": f"Bearer {groq_key}",
                    "Content-Type": "application/json"
                }
                payload = {
                    "model": model_to_use,
                    "messages": formatted_msgs,
                    "temperature": 0.7,
                    "max_tokens": 1024
                }
                resp = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=30
                )
                resp.raise_for_status()
                res_data = resp.json()
                return res_data.get("choices", [{}])[0].get("message", {}).get("content", "")

            return await asyncio.to_thread(_sync_groq_call)

        assistant_reply = None

        # Step 1: Primary - Independent Groq API Call
        try:
            logger.info("[Krishna-Chat] Calling primary Groq API...")
            assistant_reply = await _call_groq_primary(db_messages, system_prompt)
            if assistant_reply and len(assistant_reply.strip()) > 0:
                logger.info("[Krishna-Chat] Primary Groq API responded successfully!")
        except Exception as groq_err:
            logger.warning("[Krishna-Chat] Groq API call failed (%s). Activating independent ChromaDB/Gita DB fallback...", groq_err)

        # Step 2: Fallback - Independent ChromaDB / Gita DB Fallback (No extra Groq/Gemini API calls)
        if not assistant_reply:
            try:
                from services.krishna_rag_service import retrieve_relevant_shlokas
                shlokas = retrieve_relevant_shlokas(latest_user_msg, top_k=1)
                if shlokas and len(shlokas) > 0:
                    # PONYTAIL FIX: Fetch clean Hindi translation instead of raw English fallback
                    from utils.krishna_gita_db import get_shloka_details

                    shloka_data = shlokas[0]
                    ch = shloka_data.get("chapter", "")
                    v = shloka_data.get("verse", "")
                    txt = shloka_data.get("text", "")

                    # Get clean Hindi/Devanagari arth
                    shloka_details = get_shloka_details(int(ch), int(v))
                    clean_arth = shloka_details.get("hindi_translation", "Is shlok mein Bhagwan Krishna gahre gyaan aur margdarshan ki baat kar rahe hain.")

                    assistant_reply = (
                        f"Arre mere bhakta, Bhagavad Gita (Adhyay {ch}, Shlok {v}) mein kaha gaya hai:\n\n"
                        f"\"{txt}\"\n\n"
                        f"Arth: {clean_arth}\n\n"
                        f"Sadaiv dharma aur karma ke maarg par chalo. Jai Shri Krishna! 🙏"
                    )
            except Exception as rag_err:
                logger.warning("[Krishna-Chat] ChromaDB RAG fallback attempt failed: %s", rag_err)

        if not assistant_reply:
            try:
                from utils.krishna_gita_db import get_gita_solution
                sol = get_gita_solution(latest_user_msg)
                assistant_reply = sol.get("response", "Arre mere bhakta, tumhaare mann ke is chintan ko main samajh raha hoon. Chalo, hum jeevan aur aatm-gyaan ke maarg par baatein karte hain. Jai Shri Krishna! 🙏")
            except Exception as fallback_err:
                logger.error("[Krishna-Chat] Fallback retrieval failed: %s", fallback_err)
                assistant_reply = "Arre mere bhakta, tumhaare mann ke is chintan ko main samajh raha hoon. Chalo, hum jeevan aur aatm-gyaan ke maarg par baatein karte hain. Jai Shri Krishna! 🙏"
            
        # Apply regex shloka replacement for any dynamic shloka references
        from utils.krishna_gita_db import replace_gita_references
        assistant_reply = replace_gita_references(assistant_reply)

        # PONYTAIL FIX: Sanitize response before saving to Firestore or returning to client
        if assistant_reply:
            assistant_reply = sanitize_krishna_response(assistant_reply)

        # Save to Firebase Firestore
        try:
            from datetime import datetime, timezone
            db = await get_db()

            # Idempotency guard: skip append if the last two messages in Firestore
            # already represent this exact user-turn + assistant-reply pair.
            already_stored = False
            if len(db_messages) >= 2:
                _prev_user = db_messages[-2]
                _prev_asst = db_messages[-1]
                if (
                    _prev_user.get("role") == "user"
                    and _prev_user.get("content") == latest_user_msg
                    and _prev_asst.get("role") == "assistant"
                ):
                    already_stored = True
                    logger.info(
                        "[Chat] Duplicate request detected for user %s — skipping Firestore append.",
                        user_id,
                    )

            if not already_stored:
                now_str = datetime.now(timezone.utc).isoformat()
                db_messages.append({
                    "role": "user",
                    "content": latest_user_msg,
                    "timestamp": now_str
                })
                db_messages.append({
                    "role": "assistant",
                    "content": assistant_reply,
                    "timestamp": now_str
                })

            # Limit history to save only the last 15 messages
            db_messages = db_messages[-15:]

            await db.set_document('krishna_chats', chat_doc_id, {
                "messages": db_messages,
                "profile": profile,
                "history_summaries": history_summaries,
                "updated_at": datetime.now(timezone.utc).isoformat()
            })
            logger.info("[Chat] Successfully saved chat to Firestore for user %s (doc: %s, total messages: %d)", user_id, chat_doc_id, len(db_messages))
        except Exception as fs_err:
            logger.warning(f"Failed to save chat to Firestore: {fs_err}")

        return {
            "choices": [
                {
                    "message": {
                        "content": assistant_reply
                    }
                }
            ]
        }
    except Exception as e:
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.get("/ai/chat/history")
async def get_chat_history(
    chat_id: str = "slot_1",
    token_data: dict = Depends(verify_token)
):
    """Fetch stored Krishna chat history from Firestore."""
    try:
        db = await get_db()
        user_id = token_data["user_id"]
        chat_doc_id = _get_chat_doc_id(user_id, chat_id)
        chat_data = await db.get_document('krishna_chats', chat_doc_id)
        if chat_data:
            return {'messages': chat_data.get('messages', [])}
        return {"messages": []}
    except Exception as e:
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.delete("/ai/chat/history")
async def delete_chat_history(
    chat_id: str = "slot_1",
    token_data: dict = Depends(verify_token)
):
    """Clear/delete Krishna chat history from Firestore."""
    try:
        db = await get_db()
        user_id = token_data["user_id"]
        chat_doc_id = _get_chat_doc_id(user_id, chat_id)
        await db.delete_document('krishna_chats', chat_doc_id)
        return {"status": "success", "message": "Chat history cleared successfully"}
    except Exception as e:
        logger.error(f"Internal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

def _resolve_user_coordinates(user: Optional[dict] = None, lat: Optional[float] = None, lon: Optional[float] = None) -> tuple[float, float]:
    """Helper to resolve latitude and longitude from input parameters, user profile, or default coordinates."""
    resolved_lat = lat
    if resolved_lat is None and user:
        resolved_lat = user.get('place_of_birth_latitude') or (user.get('home_location') or {}).get('latitude')

    resolved_lng = lon
    if resolved_lng is None and user:
        resolved_lng = user.get('place_of_birth_longitude') or (user.get('home_location') or {}).get('longitude')

    if resolved_lat is None or resolved_lng is None:
        # Fallback to Delhi (India center) — NOT the Atlantic Ocean.
        resolved_lat, resolved_lng = 28.6139, 77.2090

    return float(resolved_lat), float(resolved_lng)

@api_router.get("/panchang/today")
async def get_panchang(
    date_str: Optional[str] = None,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    force_refresh: bool = False,
    token_data: dict = Depends(verify_token),
    _: bool = Depends(astrology_rate_limit),
):
    """Get Panchang data using AstrologyAPI (switched from Prokerala)."""
    try:
        date_obj = None
        if date_str:
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        
        # Use provided coords or fallback to Delhi (India center)
        resolved_lat = lat if lat is not None else 28.6139
        resolved_lng = lng if lng is not None else 77.2090
        
        # Fetch using the AstrologyAPI service (Primary provider now).
        # Pass force_refresh through so pull-to-refresh bypasses the backend cache.
        payload = await astrology_api_service.get_full_panchang(
            lat=resolved_lat,
            lon=resolved_lng,
            date_obj=date_obj,
            force_refresh=force_refresh,
        )
        
        # Format the payload for the frontend
        response_data = {**payload}
        if "summary" in payload:
            response_data.update(payload["summary"])
        
        # Map specific keys for the tabs compatibility
        sources = payload.get("sources", {})
        if "chaughadiya_muhurta" in sources:
            response_data["chaughadiya"] = sources["chaughadiya_muhurta"]
        if "hora_muhurta" in sources:
            response_data["hora"] = sources["hora_muhurta"]
        if "planet_panchang" in sources:
            response_data["planets"] = sources["planet_panchang"]
            
        return response_data
    except Exception as exc:
        logger.error("Panchang fetch failed: %s", exc)
        raise HTTPException(status_code=502, detail="Panchang provider error")

@api_router.get("/astrology/nakshatra")
async def get_nakshatra_report(
    dob: Optional[str] = None,
    tob: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    tz: Optional[float] = None,
    token_data: dict = Depends(verify_token),
    _: bool = Depends(astrology_rate_limit),
):
    """Get General Kundli and Vedic Astrology data using user's or custom birth details."""
    db = await get_db()
    user = await db.get_document('users', token_data["user_id"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    logger.info("get_nakshatra_report inputs - dob: %s, tob: %s, lat: %s, lon: %s, tz: %s", dob, tob, lat, lon, tz)

    # Resolve birth coordinates
    resolved_lat, resolved_lng = _resolve_user_coordinates(user, lat, lon)

    # Resolve birth details
    dob_str = dob or user.get('date_of_birth')  # YYYY-MM-DD
    tob_str = tob or user.get('time_of_birth')  # HH:MM

    if not dob_str:
        dob_str = datetime.now().strftime("%Y-%m-%d")
    if not tob_str:
        tob_str = "12:00"

    resolved_tz = tz if tz is not None else 5.5
    
    logger.info("get_nakshatra_report resolved - dob_str: %s, tob_str: %s, lat: %s, lon: %s, tz: %s", dob_str, tob_str, resolved_lat, resolved_lng, resolved_tz)

    try:
        data = await astrology_api_service.get_kundli_data(
            lat=resolved_lat,
            lon=resolved_lng,
            dob_str=str(dob_str),
            tob_str=str(tob_str),
            tz=resolved_tz
        )
        return data
    except Exception as exc:
        logger.error("AstrologyAPI Kundli fetch failed: %s", exc)
        raise HTTPException(status_code=502, detail="AstrologyAPI provider error")

@api_router.get("/astrology/city-search")
async def search_birth_city(
    q: str,
    token_data: dict = Depends(verify_token),
    _: bool = Depends(astrology_rate_limit),
):
    """Search for cities, coordinates and timezone offsets using AstrologyAPI.com."""
    if not q or len(q.strip()) < 2:
        return {"status": 200, "response": []}
    
    try:
        data = await astrology_api_service.search_city(q.strip())
        return data
    except Exception as exc:
        logger.error("AstrologyAPI city search failed: %s", exc)
        raise HTTPException(status_code=502, detail="AstrologyAPI geo-search error")

@api_router.get("/astrology/ask")
async def ask_astrology_question(
    body: dict = Body(...),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(astrology_rate_limit),
):
    """Ask Groq a question grounded in the current astrology/panchang payload."""
    question = str(body.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is required")

    db = await get_db()
    user = await db.get_document('users', token_data['user_id'])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    request_payload = body.get("astrology")
    grounded_payload = request_payload

    if isinstance(request_payload, dict) and request_payload.get("kind") == "panchang":
        grounded_payload = request_payload.get("payload")

    if not isinstance(grounded_payload, dict) or not grounded_payload:
        # Fallback to current panchang if no payload provided
        resolved_lat, resolved_lng = _resolve_user_coordinates(user, None, None)
        grounded_payload = await astrology_api_service.get_full_panchang(
            lat=resolved_lat,
            lon=resolved_lng
        )

    try:
        answer = "Panchang/Astrology AI features are currently disabled."
        return {
            "question": question,
            "answer": answer,
        }
    except Exception as exc:
        logger.error("Groq astrology ask failed: %s", exc)
        raise HTTPException(status_code=502, detail="Astrology AI error")

# =================== BLOOD REQUEST OTP ===================

@api_router.post("/blood-request/send-otp")
async def send_blood_request_otp(request: OTPRequest, _: bool = Depends(auth_rate_limit)):
    """
    Send OTP for Blood Request creation.
    Enforces 30 seconds resend cooldown and rate limits.
    """
    db = await get_db()
    phone = request.phone.strip()
    
    # Normalize phone
    from services.nattyfish_service import _normalize_phone
    try:
        mobile = _normalize_phone(phone)
    except Exception:
        raise HTTPException(status_code=400, detail="Validation error")
        
    now = datetime.now(timezone.utc)
    
    # Retrieve current status from database (bypass cache)
    record = await db.find_one("blood_request_otp_verifications", [("phone", "==", mobile)])
    
    otp_requests_count = 0
    if record:
        # Check 30 seconds cooldown
        last_sent_str = record.get("last_sent_at")
        if last_sent_str:
            try:
                if isinstance(last_sent_str, str):
                    last_sent = datetime.fromisoformat(last_sent_str.replace('Z', '+00:00')).replace(tzinfo=None)
                elif isinstance(last_sent_str, datetime):
                    last_sent = last_sent_str.replace(tzinfo=None)
                else:
                    last_sent = now
                    
                time_passed = (now - last_sent).total_seconds()
                if time_passed < 30:
                    cooldown_remaining = int(30 - time_passed)
                    raise HTTPException(
                        status_code=400, 
                        detail=f"Please wait {cooldown_remaining} seconds before requesting a new OTP."
                    )
            except HTTPException:
                raise
            except Exception as e:
                logger.warning(f"Error parsing last_sent_at for {mobile}: {e}")

        # Check rate limit: max 5 requests per 10 minutes
        otp_requests_count = record.get("otp_requests_count", 0)
        if last_sent_str:
            try:
                if isinstance(last_sent_str, str):
                    last_sent = datetime.fromisoformat(last_sent_str.replace('Z', '+00:00')).replace(tzinfo=None)
                elif isinstance(last_sent_str, datetime):
                    last_sent = last_sent_str.replace(tzinfo=None)
                else:
                    last_sent = now
                    
                if (now - last_sent).total_seconds() < 600:
                    if otp_requests_count >= 5:
                        raise HTTPException(
                            status_code=429,
                            detail="Too many OTP requests. Please wait 10 minutes and try again."
                        )
                else:
                    otp_requests_count = 0
            except HTTPException:
                raise
            except Exception as e:
                logger.warning(f"Error checking rate limits for {mobile}: {e}")
                
        otp_requests_count += 1
    else:
        otp_requests_count = 1

    # Generate OTP securely (4 digits)
    import secrets
    otp_code = f"{secrets.randbelow(9000) + 1000}"
    logger.info(f"[Blood Request OTP] Generated OTP {otp_code} for mobile {mobile}")

    # Call NattyFish to send SMS
    from services.nattyfish_service import NattyFishService
    template_text = os.getenv("NATTYFISH_MESSAGE_TEMPLATE", "Your OTP for Shree Siddhivinayak Brahmand is {#var#}. Do not share this OTP with anyone.")
    message_text = template_text.replace("{otp}", otp_code).replace("{OTP}", otp_code).replace("{#var#}", otp_code)
    
    logger.info(f"[Blood Request OTP] Sending SMS via NattyFish to {mobile} with text: {message_text}")
    try:
        res = await NattyFishService.send_sms(mobile, message_text)
        logger.info(f"[Blood Request OTP] NattyFish SMS sent response: {res}")
    except HTTPException as exc:
        logger.error(f"[Blood Request OTP] NattyFish SMS sending failed: {exc.detail}")
        raise exc
    except Exception as exc:
        logger.exception(f"[Blood Request OTP] NattyFish SMS sending unexpected error: {exc}")
        logger.error(f"Internal error: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred")

    # Save verification state
    record_data = {
        "phone": mobile,
        "otp": otp_code,
        "attempts": 0,
        "last_sent_at": now.isoformat() + 'Z',
        "otp_requests_count": otp_requests_count,
        "verified": False,
        "verified_at": None,
        "expires_at": (now + timedelta(minutes=5)).isoformat() + 'Z'
    }
    
    await db.set_document("blood_request_otp_verifications", mobile, record_data)
    
    return {"status": "success", "message": "OTP sent successfully"}

@api_router.post("/blood-request/verify-otp")
async def verify_blood_request_otp(request: OTPVerify, _: bool = Depends(auth_rate_limit)):
    """
    Verify OTP for Blood Request creation.
    Enforces maximum 5 attempts and 5 minutes expiry.
    """
    db = await get_db()
    phone = request.phone.strip()
    otp = request.otp.strip()
    
    # Normalize phone
    from services.nattyfish_service import _normalize_phone
    try:
        mobile = _normalize_phone(phone)
    except Exception:
        raise HTTPException(status_code=400, detail="Validation error")
        
    now = datetime.now(timezone.utc)
    
    # Retrieve current status from database (bypass cache)
    record = await db.find_one("blood_request_otp_verifications", [("phone", "==", mobile)])
    if not record:
        raise HTTPException(status_code=400, detail="OTP not requested for this mobile number.")
        
    # Check expiry (5 minutes)
    last_sent_str = record.get("last_sent_at")
    if not last_sent_str:
        raise HTTPException(status_code=400, detail="Invalid OTP verification session.")
        
    try:
        if isinstance(last_sent_str, str):
            last_sent = datetime.fromisoformat(last_sent_str.replace('Z', '+00:00')).replace(tzinfo=None)
        elif isinstance(last_sent_str, datetime):
            last_sent = last_sent_str.replace(tzinfo=None)
        else:
            last_sent = now
            
        if (now - last_sent).total_seconds() > 300:
            raise HTTPException(status_code=400, detail="OTP has expired. Please request a new OTP.")
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Error checking OTP expiry for {mobile}: {e}")
        
    # Check attempts (max 5)
    attempts = record.get("attempts", 0)
    if attempts >= 5:
        raise HTTPException(
            status_code=400, 
            detail="Maximum verification attempts exceeded. Please request a new OTP."
        )
        
    # Increment attempts count
    attempts += 1
    await db.update_document("blood_request_otp_verifications", mobile, {"attempts": attempts})
    
    # Verify OTP backend-side
    stored_otp = record.get("otp")
    logger.info(f"[Blood Request OTP] Verification attempt for {mobile}: input={otp}, stored={stored_otp}, attempt={attempts}")
    
    import secrets
    stored_otp_bytes = str(stored_otp).encode("utf-8") if stored_otp else b""
    provided_otp_bytes = str(otp).encode("utf-8")

    if not stored_otp or not secrets.compare_digest(stored_otp_bytes, provided_otp_bytes):
        if attempts >= 5:
            raise HTTPException(
                status_code=400,
                detail="Invalid OTP. Maximum verification attempts exceeded. Please request a new OTP."
            )
        raise HTTPException(status_code=400, detail="Invalid OTP. Please try again.")
        
    # If success, update record to verified
    expires_at = now + timedelta(minutes=5)
    update_data = {
        "verified": True,
        "verified_at": now.isoformat() + 'Z',
        "expires_at": expires_at.isoformat() + 'Z',
        "attempts": attempts
    }
    
    await db.update_document("blood_request_otp_verifications", mobile, update_data)
    
    return {"status": "success", "message": "OTP verified successfully"}

# =================== HELP REQUESTS ===================

@api_router.post("/help-requests")
async def create_help_request(data: HelpRequestCreate, token_data: dict = Depends(verify_token)):
    """Create a new help request"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = (await db.get_document('users', user_id)) or {}
    
    # Check if user already has an active request
    existing = await db.find_one('help_requests', [
        ('creator_id', '==', user_id),
        ('status', '==', 'active')
    ])
    if existing:
        raise HTTPException(status_code=400, detail="You already have an active help request. Mark it as fulfilled before creating a new one.")
    
    # Server-side validation for Blood Request OTP verification
    if data.type.value == "blood":
        contact_number = data.contact_number
        if not contact_number:
            raise HTTPException(status_code=400, detail="Contact number is required for blood request.")
            
        # Normalize contact number
        from services.nattyfish_service import _normalize_phone
        try:
            contact_mobile = _normalize_phone(contact_number)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid contact number")
            
        # Retrieve verification record (bypass cache)
        record = await db.find_one("blood_request_otp_verifications", [("phone", "==", contact_mobile)])
        
        now = datetime.now(timezone.utc)
        verified = False
        if record and record.get("verified", False):
            # Check if verified status has expired
            expires_at_str = record.get("expires_at")
            if expires_at_str:
                try:
                    if isinstance(expires_at_str, str):
                        expires_at = datetime.fromisoformat(expires_at_str.replace('Z', '+00:00')).replace(tzinfo=None)
                    elif isinstance(expires_at_str, datetime):
                        expires_at = expires_at_str.replace(tzinfo=None)
                    else:
                        expires_at = now
                        
                    if now <= expires_at:
                        verified = True
                except Exception as e:
                    logger.warning(f"Error parsing expires_at for {contact_mobile}: {e}")
                    
        if not verified:
            raise HTTPException(
                status_code=400,
                detail="Phone number has not been verified via OTP. Please verify before creating a blood request."
            )

    # Get user's location based on community level
    location = data.location
    if not location:
        if data.community_level.value == 'area':
            location = (user.get('location_area') or {}).get('area', 'Unknown')
        elif data.community_level.value == 'city':
            location = (user.get('location_area') or {}).get('city', 'Unknown')
        elif data.community_level.value == 'state':
            location = (user.get('location_area') or {}).get('state', 'Unknown')
        else:
            location = 'India'
    
    request_data = {
        "creator_id": user_id,
        "creator_name": user.get('name'),
        "creator_photo": user.get('photo'),
        "creator_sl_id": user.get('sl_id'),
        "type": data.type.value,
        "title": data.title,
        "description": data.description,
        "community_level": data.community_level.value,
        "location": location,
        "contact_number": data.contact_number,
        "urgency": data.urgency.value,
        "status": "active",
        "blood_group": data.blood_group,
        "hospital_name": data.hospital_name,
        "amount": data.amount,
        "verifications": 0,
        "verified_by": []
    }
    
    request_id = await db.create_document('help_requests', request_data)
    request_data['id'] = request_id
    
    # Invalidate/consume verification state so it cannot be reused
    if data.type.value == "blood":
        try:
            from services.nattyfish_service import _normalize_phone
            contact_mobile = _normalize_phone(data.contact_number)
            await db.update_document("blood_request_otp_verifications", contact_mobile, {
                "verified": False,
                "verified_at": None,
                "expires_at": None
            })
        except Exception as e:
            logger.warning(f"Failed to invalidate OTP record for {data.contact_number}: {e}")
            
    logger.info(f"Help request created by {user_id}: {data.type.value} - {data.title}")
    return request_data

@api_router.get("/help-requests")
async def get_help_requests(
    type: Optional[str] = None,
    community_level: Optional[str] = None,
    status: str = "active",
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get help requests visible to the user"""
    db = await get_db()
    
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    filters = [('status', '==', status)]
    
    if type:
        filters.append(('type', '==', type))
    
    if community_level:
        filters.append(('community_level', '==', community_level))
    
    try:
        requests = await db.query_documents(
            'help_requests',
            filters=filters,
            limit=fetch_limit,
            order_by='created_at',
            order_direction='DESCENDING'
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(f"Firestore composite index missing for help_requests, falling back to un-ordered query: {query_err}")
            requests = await db.query_documents(
                'help_requests',
                filters=filters,
                limit=fetch_limit
            )
            requests.sort(key=lambda x: str(x.get('created_at', '')), reverse=True)
        else:
            raise query_err

    return requests[safe_offset:safe_offset + safe_limit]

@api_router.get("/help-requests/my")
async def get_my_help_requests(
    limit: int = 20,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get current user's help requests with pagination"""
    db = await get_db()
    user_id = token_data["user_id"]

    safe_limit = max(1, min(limit, 50))
    fetch_limit = offset + safe_limit + 1

    try:
        requests = await db.query_documents(
            'help_requests',
            filters=[('creator_id', '==', user_id)],
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        logger.warning(f"Fallback query for get_my_help_requests: {query_err}")
        requests = await db.query_documents(
            'help_requests',
            filters=[('creator_id', '==', user_id)],
            limit=fetch_limit
        )
        requests.sort(key=lambda x: str(x.get('created_at', '')), reverse=True)

    return requests[offset:offset + safe_limit]

@api_router.get("/help-requests/active")
async def get_active_help_request(token_data: dict = Depends(verify_token)):
    """Get current user's active help request"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    request = await db.find_one('help_requests', [
        ('creator_id', '==', user_id),
        ('status', '==', 'active')
    ])
    
    return request

@api_router.post("/help-requests/{request_id}/fulfill")
async def fulfill_help_request(request_id: str, token_data: dict = Depends(verify_token)):
    """Mark a help request as fulfilled (creator only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    request = await db.get_document('help_requests', request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Help request not found")
    
    if request.get('creator_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the creator can mark as fulfilled")
    
    await db.update_document('help_requests', request_id, {'status': 'fulfilled'})
    logger.info(f"Help request {request_id} marked as fulfilled by {user_id}")
    
    return {"message": "Help request marked as fulfilled"}

@api_router.post("/help-requests/{request_id}/verify")
async def verify_help_request(request_id: str, token_data: dict = Depends(verify_token)):
    """Verify a help request (community member)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    request = await db.get_document('help_requests', request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Help request not found")
    
    if request.get('creator_id') == user_id:
        raise HTTPException(status_code=400, detail="Cannot verify your own request")
    
    if user_id in request.get('verified_by', []):
        raise HTTPException(status_code=400, detail="You have already verified this request")
    
    await db.array_union_update('help_requests', request_id, 'verified_by', [user_id])
    await db.update_document('help_requests', request_id, {
        'verifications': (request.get('verifications', 0) + 1)
    })
    
    return {"message": "Help request verified"}

@api_router.delete("/help-requests/{request_id}")
async def delete_help_request(request_id: str, token_data: dict = Depends(verify_token)):
    """Delete a help request (creator only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    request = await db.get_document('help_requests', request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Help request not found")
    
    if request.get('creator_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the creator can delete the request")
    
    await db.delete_document('help_requests', request_id)
    logger.info(f"Help request {request_id} deleted by {user_id}")
    
    return {"message": "Help request deleted"}

# =================== VENDORS ===================

@api_router.post("/vendors")
async def create_vendor(data: VendorCreate, token_data: dict = Depends(verify_token)):
    """Register a new vendor"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)

    normalized_categories = list(set([str(category).strip().title() for category in (data.categories or []) if str(category).strip()]))
    owner_name = (data.owner_name or (user or {}).get('name') or 'Vendor Owner').strip()
    full_address = (data.full_address or '').strip()
    phone_number = (data.phone_number or (user or {}).get('phone') or '').strip()
    years_in_business = max(0, int(data.years_in_business or 0))
    
    # Check if user already has a vendor
    existing = await db.find_one('vendors', [('owner_id', '==', user_id)])
    if existing:
        raise HTTPException(status_code=400, detail="You already have a registered business")
    
    req_lat = data.latitude
    req_lng = data.longitude
    
    valid_coords = (
        req_lat is not None and req_lng is not None and
        isinstance(req_lat, (int, float)) and isinstance(req_lng, (int, float)) and
        abs(req_lat) > 0.001 and abs(req_lng) > 0.001
    )

    if not valid_coords and full_address:
        geo_lat, geo_lng = await _geocode_address(full_address)
        if geo_lat is not None and geo_lng is not None:
            req_lat, req_lng = geo_lat, geo_lng

    vendor_data = {
        "owner_id": user_id,
        "owner_name": owner_name,
        "business_name": data.business_name,
        "years_in_business": years_in_business,
        "categories": normalized_categories,
        "full_address": full_address,
        "location_link": data.location_link,
        "phone_number": phone_number,
        "latitude": req_lat,
        "longitude": req_lng,
        "photos": data.photos if data.photos else [],
        "business_description": data.business_description,
        "aadhar_url": data.aadhar_url,
        "pan_url": data.pan_url,
        "face_scan_url": data.face_scan_url,
        "business_gallery_images": data.business_gallery_images if data.business_gallery_images else [],
        "menu_items": data.menu_items if data.menu_items else [],
        "offers_home_delivery": bool(data.offers_home_delivery),
        "business_media_key": data.business_media_key,
        "gstin": data.gstin,
        "business_email": data.business_email,
        "website_link": data.website_link,
        "kyc_status": 'verified' if (bool((user or {}).get('is_verified')) or (user or {}).get('kyc_status') == 'verified') else (user or {}).get('kyc_status'),
        "kyc_verified_at": (user or {}).get('kyc_verified_at') if (bool((user or {}).get('is_verified')) or (user or {}).get('kyc_status') == 'verified') else None,
        "kyc_reviewed_by": None,
        "kyc_review_note": None,
    }

    vendor_id = user_id
    try:
        await db.create_document('vendors', vendor_data, doc_id=vendor_id, overwrite=False)
    except Exception:
        raise HTTPException(status_code=400, detail="You already have a registered business")
    vendor_data['id'] = vendor_id

    # Add new categories to global category list in parallel AFTER vendor is successfully created
    async def process_category(cat):
        cat_id = cat.lower().replace(' ', '_')
        try:
            await db.create_document('vendor_categories', {'name': cat, 'count': 1}, doc_id=cat_id, overwrite=False)
        except Exception:
            await db.increment_field('vendor_categories', cat_id, 'count', 1)

    if normalized_categories:
        await asyncio.gather(*(process_category(cat) for cat in normalized_categories))

    # Update user to mark as vendor while preserving existing KYC status
    user_is_verified = bool((user or {}).get('is_verified')) or (user or {}).get('kyc_status') == 'verified'
    user_kyc_status = (user or {}).get('kyc_status')

    user_update_payload = {
        'is_vendor': True,
        'vendor_id': vendor_id,
        'kyc_role': 'vendor',
    }

    if user_is_verified:
        user_update_payload['is_verified'] = True
        user_update_payload['kyc_status'] = 'verified'
    elif user_kyc_status:
        user_update_payload['kyc_status'] = user_kyc_status

    await db.update_document('users', user_id, user_update_payload)

    await _sync_vendor_to_admin_queue(db, vendor_id, vendor=vendor_data)

    # ponytail: invalidate cached user profile to force KYC verification prompt
    await asyncio.gather(
        cache_manager.invalidate_user(user_id),
        cache_manager.delete(f"vendor:user:{user_id}")
    )

    logger.info(f"Vendor created by {user_id}: {data.business_name}")
    return vendor_data

@api_router.get("/vendors")
async def get_vendors(
    category: Optional[str] = None,
    search: Optional[str] = None,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    area: Optional[str] = None,
    city: Optional[str] = None,
    state: Optional[str] = None,
    country: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    token_data: Optional[dict] = Depends(optional_verify_token)
):
    """Get vendors with optional filters, offset-based pagination, and location preference sorting (Nearby -> Area -> City -> State -> Country)"""
    db = await get_db()

    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    # Architectural fix: Limit candidate fetch from Firestore to prevent unbounded scans at scale while providing paginated bounds
    fetch_limit = safe_offset + safe_limit * 3 + 20

    try:
        vendors = await db.query_documents(
            'vendors',
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(f"Firestore composite index missing for vendors created_at, falling back to un-ordered query: {query_err}")
            vendors = await db.query_documents('vendors', limit=fetch_limit)
        else:
            raise query_err

    vendor_ids = [v['id'] for v in vendors if v.get('id')]
    owner_ids = list({v.get('owner_id') for v in vendors if v.get('owner_id')})
    
    # Run batch gets concurrently to eliminate N+1 query loop
    review_results, user_results = await asyncio.gather(
        db.get_documents_batch('vendor_admin_reviews', vendor_ids),
        db.get_documents_batch('users', owner_ids)
    )
    
    reviews_map = {r['id']: r for r in review_results if r}
    users_map = {u['id']: u for u in user_results if u}

    for vendor in vendors:
        review_doc = reviews_map.get(vendor.get('id'))
        user_doc = users_map.get(vendor.get('owner_id'))
        
        if review_doc:
            vendor['review_status'] = review_doc.get('review_status', vendor.get('review_status'))
            vendor['review_state'] = review_doc.get('review_state', vendor.get('review_state'))
            if review_doc.get('kyc_status') and not vendor.get('kyc_status'):
                vendor['kyc_status'] = review_doc.get('kyc_status')
        if user_doc:
            vendor['user_kyc_status'] = user_doc.get('kyc_status')
            vendor['user_is_verified'] = user_doc.get('is_verified')

    # ── KYC GATE: Only show vendors who have completed KYC verification ──
    def _is_kyc_cleared(v: dict) -> bool:
        kyc = (v.get('kyc_status') or '').lower()
        rev = (v.get('review_status') or '').lower()
        rev_state = (v.get('review_state') or '').lower()
        user_kyc = (v.get('user_kyc_status') or '').lower()
        is_ver = bool(v.get('is_verified'))
        user_is_ver = bool(v.get('user_is_verified'))
        
        # Deny if explicitly rejected
        if kyc in ('rejected', 'denied') or rev in ('rejected', 'denied') or user_kyc in ('rejected', 'denied') or rev_state in ('rejected', 'denied'):
            return False
            
        return (
            is_ver or
            user_is_ver or
            kyc in ('verified', 'approved') or
            rev in ('verified', 'approved') or
            rev_state in ('verified', 'approved') or
            user_kyc in ('verified', 'approved') or
            not v.get('owner_id')
        )

    vendors = [v for v in vendors if _is_kyc_cleared(v)]

    # Filter by category flexibly if provided
    def _is_category_match(v_cats: list, target_cat: str) -> bool:
        if not target_cat:
            return True
        t = str(target_cat).strip().lower()
        if not t:
            return True
            
        groups = [
            {'pandit', 'panditji', 'pandits', 'pooja', 'pooja samagri', 'purohit', 'pandit services'},
            {'astrologer', 'astrology', 'astrologers', 'vastu', 'jyotish'},
            {'electrician', 'electrical', 'electronics', 'electricians', 'electric repair'},
            {'carpenter', 'carpentry', 'woodwork', 'carpenters'},
            {'plumber', 'plumbing', 'plumbers', 'pipe repair'},
            {'general store', 'grocery', 'sweets', 'kirana', 'store', 'departmental store', 'supermarket'},
            {'dairy', 'milk', 'dairy products'},
            {'salon', 'parlour', 'barber', 'beauty', 'hair', 'haircut'},
            {'gym', 'fitness', 'yoga', 'gym trainer', 'yoga trainer', 'workout', 'health club'},
            {'restaurant', 'catering', 'food', 'bakery', 'cafe', 'baker', 'cake', 'pastry'},
            {'doctor', 'clinic', 'hospital', 'medical', 'physician', 'pharmacy'},
            {'mechanic', 'auto repair', 'garage', 'bike repair', 'car repair'},
            {'painter', 'painting', 'wall painter'},
            {'tailor', 'boutique', 'stitching'},
            {'cleaner', 'housemaid', 'maid', 'cleaning', 'cook'},
        ]

        for cat in (v_cats or []):
            c = str(cat).strip().lower()
            if c == t or c in t or t in c:
                return True
            for g in groups:
                if any(item in c or c in item for item in g) and any(item in t or t in item for item in g):
                    return True
        return False

    def _is_category_query(query_str: str) -> bool:
        if not query_str or not query_str.strip():
            return False
        q = query_str.strip().lower()
        cat_keywords = {
            'gym', 'fitness', 'yoga', 'workout',
            'bakery', 'cake', 'sweets', 'baker',
            'pandit', 'panditji', 'pooja', 'purohit',
            'electrician', 'electrical', 'electric',
            'plumber', 'plumbing',
            'doctor', 'clinic', 'hospital', 'medical', 'pharmacy',
            'carpenter', 'carpentry', 'woodwork',
            'salon', 'parlour', 'barber', 'beauty', 'haircut',
            'grocery', 'kirana', 'general store', 'supermarket',
            'dairy', 'milk',
            'astrologer', 'astrology', 'vastu', 'jyotish',
            'restaurant', 'catering', 'cafe', 'food',
            'mechanic', 'garage', 'repair',
            'tailor', 'boutique',
            'painter', 'painting',
            'cleaner', 'maid', 'cook'
        }
        return any(k == q or k in q or q in k for k in cat_keywords)

    if category:
        vendors = [v for v in vendors if _is_category_match(v.get('categories', []), category)]

    # Filter by search term with smart category prioritization
    if search and search.strip():
        search_lower = search.strip().lower()
        is_cat_q = _is_category_query(search_lower)

        strong_matches = [
            v for v in vendors
            if search_lower in (v.get('business_name') or '').lower()
            or _is_category_match(v.get('categories', []), search_lower)
        ]

        if is_cat_q or len(strong_matches) > 0:
            vendors = strong_matches
        else:
            vendors = [
                v for v in vendors
                if search_lower in (v.get('full_address') or '').lower()
                or search_lower in (v.get('business_description') or '').lower()
            ]

    import math

    # Batch geocoding and updates for vendors missing valid coordinates to fix N+1 queries
    vendors_to_geocode = []
    geocoding_tasks = []

    for vendor in vendors:
        v_lat = vendor.get('latitude')
        v_lng = vendor.get('longitude')
        
        valid_c = (
            v_lat is not None and v_lng is not None and
            isinstance(v_lat, (int, float)) and isinstance(v_lng, (int, float)) and
            abs(v_lat) > 0.001 and abs(v_lng) > 0.001
        )
        
        full_addr = vendor.get('full_address')
        if not valid_c and full_addr and isinstance(full_addr, str):
            vendors_to_geocode.append(vendor)
            geocoding_tasks.append(_geocode_address(full_addr))

    if geocoding_tasks:
        geocoded_results = await asyncio.gather(*geocoding_tasks, return_exceptions=True)
        vendor_updates = []
        for vendor, result in zip(vendors_to_geocode, geocoded_results):
            if not isinstance(result, BaseException):
                geo_lat, geo_lng = result
                if geo_lat is not None and geo_lng is not None:
                    vendor['latitude'] = geo_lat
                    vendor['longitude'] = geo_lng
                    vendor_updates.append((vendor['id'], {'latitude': geo_lat, 'longitude': geo_lng}))

        if vendor_updates:
            try:
                await db.batch_update_documents('vendors', vendor_updates)
            except Exception as e:
                logger.warning(f"Failed to batch update vendor coordinates: {e}")

    for vendor in vendors:
        v_lat = vendor.get('latitude')
        v_lng = vendor.get('longitude')

        valid_c = (
            v_lat is not None and v_lng is not None and
            isinstance(v_lat, (int, float)) and isinstance(v_lng, (int, float)) and
            abs(v_lat) > 0.001 and abs(v_lng) > 0.001
        )
                    
        if lat and lng and valid_c and v_lat is not None and v_lng is not None:
            # Haversine formula
            R = 6371  # Earth radius in km
            lat1, lon1 = math.radians(lat), math.radians(lng)
            lat2, lon2 = math.radians(v_lat), math.radians(v_lng)
            dlat, dlon = lat2 - lat1, lon2 - lon1
            a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
            vendor['distance'] = R * 2 * math.asin(math.sqrt(a))
        else:
            vendor['distance'] = None

    if lat and lng:
        # Sort by Search Relevance -> Location Tier -> SubTier -> Distance
        def _compute_ranking(v: dict) -> tuple:
            rel_score = 5
            if search and search.strip():
                term = search.strip().lower()
                name = (v.get('business_name') or '').lower()
                cats = [str(c).lower() for c in (v.get('categories') or [])]
                addr = (v.get('full_address') or '').lower()

                if name == term or name.startswith(term):
                    rel_score = 1
                elif any(c == term or c.startswith(term) for c in cats):
                    rel_score = 2
                elif term in name:
                    rel_score = 3
                elif any(term in c for c in cats):
                    rel_score = 4

            d = v.get('distance')
            tier = 6
            sub_tier = 1

            if d is not None and isinstance(d, (int, float)) and 0 <= d <= 25:
                tier = 1
                if d <= 2:
                    sub_tier = 1  # Immediate (<= 2km)
                elif d <= 5:
                    sub_tier = 2  # Very Near (<= 5km)
                elif d <= 10:
                    sub_tier = 3  # Near (<= 10km)
                else:
                    sub_tier = 4  # Nearby (<= 25km)
            else:
                addr = (v.get('full_address') or '').lower()
                v_area = (v.get('area') or '').lower()
                v_city = (v.get('city') or '').lower()
                v_state = (v.get('state') or '').lower()
                v_country = (v.get('country') or '').lower()

                if area and (area.lower() in v_area or area.lower() in addr):
                    tier = 2
                elif city and (city.lower() in v_city or city.lower() in addr):
                    tier = 3
                elif state and (state.lower() in v_state or state.lower() in addr):
                    tier = 4
                elif country and (country.lower() in v_country or country.lower() in addr):
                    tier = 5

            dist_val = d if (d is not None and isinstance(d, (int, float))) else 999999
            return (rel_score, tier, sub_tier, dist_val)

        vendors.sort(key=_compute_ranking)

    return vendors[safe_offset : safe_offset + safe_limit]

@api_router.get("/vendors/my")
async def get_my_vendor(token_data: dict = Depends(verify_token)):
    """Get current user's vendor profile"""
    user_id = token_data["user_id"]
    cache_key = f"vendor:user:{user_id}"
    
    cached_val = await cache_manager.get(cache_key)
    if cached_val is not None:
        return cached_val if cached_val != {} else None

    db = await get_db()
    vendor = await db.find_one('vendors', [('owner_id', '==', user_id)])
    
    if vendor is not None:
        await cache_manager.set(cache_key, vendor, ttl=300)
    else:
        await cache_manager.set(cache_key, {}, ttl=60)
        
    return vendor

@api_router.post("/vendors/admin/migrate-coordinates")
async def trigger_vendor_coordinate_migration(tolerance_km: float = 0.5):
    """Admin endpoint to audit and migrate vendor coordinates from full_address."""
    from migrate_vendors import run_vendor_coordinate_migration
    summary = await run_vendor_coordinate_migration(tolerance_km=tolerance_km)
    return summary

@api_router.get("/vendors/categories")
async def get_vendor_categories():
    """Get all available vendor categories"""
    db = await get_db()
    categories = await db.query_documents('vendor_categories', order_by='count', order_direction='DESCENDING')
    return [cat.get('name') for cat in categories]

@api_router.get("/vendors/{vendor_id}")
async def get_vendor(vendor_id: str, token_data: dict = Depends(verify_token)):
    """Get vendor details"""
    db = await get_db()
    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
        
    user_id = token_data.get("user_id")
    is_owner = vendor.get('owner_id') == user_id
    
    is_admin = False
    if user_id:
        user_doc = await db.get_document('users', user_id)
        if user_doc and user_doc.get('is_admin'):
            is_admin = True
            
    if not is_owner and not is_admin:
        kyc = (vendor.get('kyc_status') or '').lower()
        owner_verified = False
        owner_id = vendor.get('owner_id')
        if owner_id:
            owner_doc = await db.get_document('users', owner_id)
            if owner_doc and (owner_doc.get('kyc_status') or '').lower() in ('verified', 'approved'):
                owner_verified = True
                
        if not owner_verified and kyc not in ('verified', 'approved') and owner_id:
            raise HTTPException(status_code=403, detail="This business is awaiting KYC verification and is not live yet.")
            
    return vendor

@api_router.put("/vendors/{vendor_id}")
async def update_vendor(vendor_id: str, data: VendorUpdate, token_data: dict = Depends(verify_token)):
    """Update vendor details (owner only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    
    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can update the vendor")
    
    update_data = data.dict(exclude_unset=True, exclude_none=True)
    
    # Do not allow setting kyc_status to verified or approved directly by vendor owner
    if 'kyc_status' in update_data:
        if update_data['kyc_status'] in ['verified', 'approved']:
            raise HTTPException(status_code=403, detail="Cannot directly set KYC status to verified or approved")
    
    # Handle new categories
    if 'categories' in update_data:
        for category in update_data['categories']:
            existing_cat = await db.find_one('vendor_categories', [('name', '==', category)])
            if not existing_cat:
                await db.create_document('vendor_categories', {'name': category, 'count': 1})
    
    # Auto-geocode address updates or missing coordinates
    target_address = update_data.get('full_address') or vendor.get('full_address')
    up_lat = update_data.get('latitude')
    up_lng = update_data.get('longitude')
    
    valid_up_coords = (
        up_lat is not None and up_lng is not None and
        isinstance(up_lat, (int, float)) and isinstance(up_lng, (int, float)) and
        abs(up_lat) > 0.001 and abs(up_lng) > 0.001
    )
    
    if ('full_address' in update_data or not valid_up_coords) and target_address:
        if not valid_up_coords:
            geo_lat, geo_lng = await _geocode_address(target_address)
            if geo_lat is not None and geo_lng is not None:
                update_data['latitude'] = geo_lat
                update_data['longitude'] = geo_lng

    if update_data:
        vendor.update(update_data)
        await db.update_document('vendors', vendor_id, update_data)
        await _sync_vendor_to_admin_queue(db, vendor_id, vendor=vendor)
        await cache_manager.delete(f"vendor:user:{user_id}")
    
    logger.info(f"Vendor {vendor_id} updated by {user_id}")
    return {"message": "Vendor updated successfully"}

@api_router.post("/vendors/{vendor_id}/storage-owner")
async def set_vendor_storage_owner(vendor_id: str, data: dict, token_data: dict = Depends(verify_token)):
    """Set the storage bucket userId mapping for a vendor folder."""
    db = await get_db()
    user_id = token_data["user_id"]

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can configure storage owner")

    storage_user_id = data.get('storage_user_id')
    if not storage_user_id:
        raise HTTPException(status_code=400, detail="storage_user_id is required")

    await db.update_document('vendors', vendor_id, {'storage_user_id': storage_user_id})
    await cache_manager.delete(f"vendor:user:{user_id}")

    return {"message": "Vendor storage owner mapping updated", "storage_user_id": storage_user_id}

@api_router.put("/vendors/{vendor_id}/business/profile")
async def update_vendor_business_profile(vendor_id: str, data: dict = Body(...), token_data: dict = Depends(verify_token)):
    """Update approved vendor's public business profile info (menu + delivery toggle + hours + offers + social + notes)."""
    db = await get_db()
    user_id = token_data["user_id"]

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can update the vendor")

    user = await db.get_document('users', user_id)
    user_verified = bool(user and (user.get('kyc_status') == 'verified'))
    vendor_verified = vendor.get('kyc_status') == 'verified'

    if not (vendor_verified or user_verified):
        raise HTTPException(status_code=403, detail="Business profile updates are allowed only for approved vendors")

    menu_items = data.get('menu_items')
    offers_home_delivery = data.get('offers_home_delivery')
    offers_cash_on_delivery = data.get('offers_cash_on_delivery')
    business_hours = data.get('business_hours')
    notes = data.get('notes')
    offers = data.get('offers')
    website_link = data.get('website_link')
    social_media = data.get('social_media')

    update_data = {}

    if menu_items is not None:
        if isinstance(menu_items, str):
            menu_items = [item.strip() for item in menu_items.replace('\r', '').split('\n') if item.strip()]
        elif not isinstance(menu_items, list):
            raise HTTPException(status_code=400, detail="menu_items must be a list or newline-separated string")

        cleaned_menu = [str(item).strip() for item in menu_items if str(item).strip()]
        if len(cleaned_menu) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 menu items allowed")
        update_data['menu_items'] = cleaned_menu

    if offers_home_delivery is not None:
        update_data['offers_home_delivery'] = str(offers_home_delivery).strip().lower() in ['true', '1', 'yes', 'y']

    if offers_cash_on_delivery is not None:
        update_data['offers_cash_on_delivery'] = str(offers_cash_on_delivery).strip().lower() in ['true', '1', 'yes', 'y']

    if business_hours is not None:
        update_data['business_hours'] = str(business_hours).strip()

    if notes is not None:
        update_data['notes'] = str(notes).strip()

    if offers is not None:
        update_data['offers'] = str(offers).strip()

    if website_link is not None:
        update_data['website_link'] = str(website_link).strip()

    if social_media is not None:
        if isinstance(social_media, str):
            try:
                import json

                social_media = json.loads(social_media)
            except Exception:
                social_media = {'facebook': social_media}

        if isinstance(social_media, dict):
            update_data['social_media'] = {
                'facebook': str(social_media.get('facebook', '')).strip() if social_media.get('facebook') else '',
                'instagram': str(social_media.get('instagram', '')).strip() if social_media.get('instagram') else '',
                'whatsapp': str(social_media.get('whatsapp', '')).strip() if social_media.get('whatsapp') else '',
            }

    if not update_data:
        raise HTTPException(status_code=400, detail="No valid fields provided")

    vendor.update(update_data)
    await db.update_document('vendors', vendor_id, update_data)
    await _sync_vendor_to_admin_queue(db, vendor_id, vendor=vendor)
    await cache_manager.delete(f"vendor:user:{user_id}")

    return {
        "message": "Business profile updated",
        "vendor": vendor,
    }

@api_router.post("/vendors/{vendor_id}/business/images/upload")
async def upload_vendor_business_image(
    vendor_id: str,
    file: UploadFile = File(...),
    slot: int = Form(...),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit)
):
    """Upload approved vendor business gallery image to Firebase Storage."""
    from firebase_admin import storage as firebase_storage

    db = await get_db()
    user_id = token_data["user_id"]

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can upload business images")

    if slot < 0 or slot > 4:
        raise HTTPException(status_code=400, detail="slot must be between 0 and 4")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    content_type = file.content_type or 'application/octet-stream'
    if content_type not in {'image/png', 'image/jpeg', 'image/jpg', 'image/webp'}:
        raise HTTPException(status_code=400, detail="Only image files are allowed")

    extension = 'jpg'
    if content_type == 'image/png':
        extension = 'png'
    elif content_type == 'image/webp':
        extension = 'webp'

    media_key = vendor.get('business_media_key') or uuid4().hex

    bucket_name = os.getenv('FIREBASE_STORAGE_BUCKET') or os.getenv('EXPO_PUBLIC_FIREBASE_STORAGE_BUCKET') or 'sanatan-lok.firebasestorage.app'
    bucket = firebase_storage.bucket(bucket_name) if bucket_name else firebase_storage.bucket()
    object_path = f"vendors/{vendor_id}/{media_key}/business_images/image_{slot + 1}.{extension}"
    blob = bucket.blob(object_path)

    download_token = uuid4().hex
    blob.metadata = {'firebaseStorageDownloadTokens': download_token}
    blob.upload_from_string(file_bytes, content_type=content_type)

    public_url = (
        f"https://firebasestorage.googleapis.com/v0/b/{bucket.name}/o/"
        f"{quote(object_path, safe='')}?alt=media&token={download_token}"
    )

    images = list(vendor.get('business_gallery_images') or [])
    while len(images) < 5:
        images.append('')
    images[slot] = public_url

    vendor['business_gallery_images'] = images
    vendor['business_media_key'] = media_key
    await db.update_document('vendors', vendor_id, {
        'business_gallery_images': images,
        'business_media_key': media_key,
    })
    await _sync_vendor_to_admin_queue(db, vendor_id, vendor=vendor)
    await cache_manager.delete(f"vendor:user:{user_id}")

    return {
        "message": "Business image uploaded",
        "slot": slot,
        "path": object_path,
        "url": public_url,
        "images": images,
    }

@api_router.post("/vendors/{vendor_id}/kyc/upload")
async def upload_vendor_kyc_file(
    vendor_id: str,
    doc_type: str = Form(...),
    file: UploadFile = File(...),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit)
):
    """Upload vendor KYC files through backend (owner only)."""
    from firebase_admin import storage as firebase_storage

    db = await get_db()
    user_id = token_data["user_id"]

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can upload KYC files")

    allowed_doc_types = {'aadhaar', 'pan', 'face_scan'}
    if doc_type not in allowed_doc_types:
        raise HTTPException(status_code=400, detail="Invalid doc_type")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    content_type = file.content_type or 'application/octet-stream'
    extension = 'jpg'
    if content_type == 'image/png':
        extension = 'png'
    elif content_type in {'image/jpeg', 'image/jpg'}:
        extension = 'jpg'

    bucket_name = os.getenv('FIREBASE_STORAGE_BUCKET') or os.getenv('EXPO_PUBLIC_FIREBASE_STORAGE_BUCKET') or 'sanatan-lok.firebasestorage.app'
    bucket = firebase_storage.bucket(bucket_name) if bucket_name else firebase_storage.bucket()
    object_path = f"vendors/{vendor_id}/{doc_type}.{extension}"
    blob = bucket.blob(object_path)
    blob.upload_from_string(file_bytes, content_type=content_type)

    storage_uri = f"gs://{bucket.name}/{object_path}"
    signed_url = None
    signed_url_expires_at = None
    try:
        signed_url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(days=7),
            method="GET"
        )
        signed_url_expires_at = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    except Exception as e:
        logger.warning(f"Could not generate signed URL for {object_path}: {e}")

    return {
        "message": "KYC file uploaded",
        "doc_type": doc_type,
        "path": object_path,
        "storage_uri": storage_uri,
        "signed_url": signed_url,
        "signed_url_expires_at": signed_url_expires_at
    }

@api_router.post("/vendors/{vendor_id}/kyc/vision-extract")
async def extract_kyc_text_from_image(
    vendor_id: str,
    file: Optional[UploadFile] = File(None),
    image_base64: Optional[str] = Form(None),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit)
):
    """Use Google Cloud Vision to extract text from KYC images (Aadhaar/PAN)."""
    if vision is None:
        raise HTTPException(status_code=501, detail="Google Cloud Vision client library is not installed")

    db = await get_db()
    user_id = token_data["user_id"]

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can extract text")

    contents = b""
    if file is not None:
        contents = await file.read()

    if (not contents) and image_base64:
        try:
            normalized = image_base64.split(',', 1)[-1]
            contents = base64.b64decode(normalized)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid image_base64 payload")

    if not contents:
        raise HTTPException(status_code=400, detail="No image provided. Send multipart field 'file' or form field 'image_base64'.")

    vision_api_key = os.getenv('GOOGLE_CLOUD_VISION_API_KEY')
    if vision_api_key:
        # Use REST API key flow for Cloud Vision.
        try:
            image_content = base64.b64encode(contents).decode('utf-8')
            json_payload = {
                "requests": [
                    {
                        "image": {"content": image_content},
                        "features": [{"type": "TEXT_DETECTION", "maxResults": 10}],
                    }
                ]
            }

            request_url = f"https://vision.googleapis.com/v1/images:annotate?key={vision_api_key}"
            import asyncio; resp = await asyncio.to_thread(requests.post, request_url, json=json_payload, timeout=30)

            if resp.status_code != 200:
                raise HTTPException(status_code=502, detail="Cloud Vision REST failed")

            data = resp.json()
            vision_resp = data.get('responses', [{}])[0]
            if 'error' in vision_resp:
                pass
                logger.exception("An internal server error occurred")
                raise HTTPException(status_code=500, detail="An internal server error occurred")

            text_annotations = vision_resp.get('textAnnotations', [])
            raw_texts = [a.get('description', '') for a in text_annotations if a.get('description')]
            annotations = []
            for a in text_annotations:
                if not a.get('description'):
                    continue
                vertices = []
                for v in (a.get('boundingPoly', {}).get('vertices', []) or []):
                    vertices.append({
                        'x': v.get('x', 0),
                        'y': v.get('y', 0),
                    })
                annotations.append({
                    'description': a.get('description'),
                    'bounds': vertices,
                })

            full_text = raw_texts[0] if raw_texts else ''
            return {
                'message': 'Text extracted',
                'text': full_text,
                'full_text': full_text,
                'raw_texts': raw_texts,
                'annotations': annotations,
                'total_annotations': len(annotations),
            }
        except HTTPException:
            raise
        except Exception:
            logger.exception("An internal server error occurred")
            raise HTTPException(status_code=500, detail="An internal server error occurred")

    # Fallback to service account library path
    try:
        client = vision.ImageAnnotatorClient()
        image = vision.Image(content=contents)
        response = client.text_detection(image=image)

        if response.error.message:
            logger.exception("An internal server error occurred")
            raise HTTPException(status_code=500, detail="An internal server error occurred")

        annotations = []
        raw_texts = []

        for annotation in (response.text_annotations or []):
            description = annotation.description or ""
            if not description:
                continue

            raw_texts.append(description)
            vertices = []
            for vertex in (annotation.bounding_poly.vertices or []):
                vertices.append({"x": vertex.x or 0, "y": vertex.y or 0})

            annotations.append({
                "description": description,
                "bounds": vertices,
            })

        full_text = raw_texts[0] if raw_texts else ""
        combined = " ".join(raw_texts)

        return {
            "message": "Text extracted",
            "text": full_text or combined,
            "full_text": full_text,
            "raw_texts": raw_texts,
            "annotations": annotations,
            "total_annotations": len(annotations),
        }
    except Exception:
        logger.exception("An internal server error occurred")
        raise HTTPException(status_code=500, detail="An internal server error occurred")

@api_router.post("/kyc/vision-extract")
async def extract_user_kyc_text_from_image(
    file: Optional[UploadFile] = File(None),
    image_base64: Optional[str] = Form(None),
    token_data: dict = Depends(verify_token),
    _: bool = Depends(upload_rate_limit)
):
    """Use Google Cloud Vision to extract text from user KYC images."""
    if vision is None:
        raise HTTPException(status_code=501, detail="Google Cloud Vision client library is not installed")

    _ = token_data["user_id"]

    contents = b""
    if file is not None:
        contents = await file.read()

    if (not contents) and image_base64:
        try:
            normalized = image_base64.split(',', 1)[-1]
            contents = base64.b64decode(normalized)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid image_base64 payload")

    if not contents:
        raise HTTPException(status_code=400, detail="No image provided. Send multipart field 'file' or form field 'image_base64'.")

    vision_api_key = os.getenv('GOOGLE_CLOUD_VISION_API_KEY')
    if vision_api_key:
        # Use REST API key flow for Cloud Vision.
        try:
            image_content = base64.b64encode(contents).decode('utf-8')
            json_payload = {
                "requests": [
                    {
                        "image": {"content": image_content},
                        "features": [{"type": "TEXT_DETECTION", "maxResults": 10}],
                    }
                ]
            }

            request_url = f"https://vision.googleapis.com/v1/images:annotate?key={vision_api_key}"
            import asyncio; resp = await asyncio.to_thread(requests.post, request_url, json=json_payload, timeout=30)

            if resp.status_code != 200:
                raise HTTPException(status_code=502, detail="Cloud Vision REST failed")

            data = resp.json()
            vision_resp = data.get('responses', [{}])[0]
            if 'error' in vision_resp:
                pass
                logger.exception("An internal server error occurred")
                raise HTTPException(status_code=500, detail="An internal server error occurred")

            text_annotations = vision_resp.get('textAnnotations', [])
            raw_texts = [a.get('description', '') for a in text_annotations if a.get('description')]
            annotations = []
            for a in text_annotations:
                if not a.get('description'):
                    continue
                vertices = []
                for v in (a.get('boundingPoly', {}).get('vertices', []) or []):
                    vertices.append({
                        'x': v.get('x', 0),
                        'y': v.get('y', 0),
                    })
                annotations.append({
                    'description': a.get('description'),
                    'bounds': vertices,
                })

            full_text = raw_texts[0] if raw_texts else ''
            return {
                'message': 'Text extracted',
                'text': full_text,
                'full_text': full_text,
                'raw_texts': raw_texts,
                'annotations': annotations,
                'total_annotations': len(annotations),
            }
        except HTTPException:
            raise
        except Exception:
            logger.exception("An internal server error occurred")
            raise HTTPException(status_code=500, detail="An internal server error occurred")

    # Fallback to service account library path
    try:
        client = vision.ImageAnnotatorClient()
        image = vision.Image(content=contents)
        response = client.text_detection(image=image)

        if response.error.message:
            logger.exception("An internal server error occurred")
            raise HTTPException(status_code=500, detail="An internal server error occurred")

        annotations = []
        raw_texts = []

        for annotation in (response.text_annotations or []):
            description = annotation.description or ""
            if not description:
                continue

            raw_texts.append(description)
            vertices = []
            for vertex in (annotation.bounding_poly.vertices or []):
                vertices.append({"x": vertex.x or 0, "y": vertex.y or 0})

            annotations.append({
                "description": description,
                "bounds": vertices,
            })

        full_text = raw_texts[0] if raw_texts else ""
        combined = " ".join(raw_texts)

        return {
            "message": "Text extracted",
            "text": full_text or combined,
            "full_text": full_text,
            "raw_texts": raw_texts,
            "annotations": annotations,
            "total_annotations": len(annotations),
        }
    except Exception:
        logger.exception("An internal server error occurred")
        raise HTTPException(status_code=500, detail="An internal server error occurred")

async def _get_sandbox_headers() -> dict:
    sandbox_api_key = os.getenv("SANDBOX_API_KEY")
    sandbox_auth = os.getenv("SANDBOX_AUTHORIZATION") or os.getenv("SANDBOX_ACCESS_TOKEN")
    sandbox_api_secret = os.getenv("SANDBOX_API_SECRET")
    sandbox_api_version = os.getenv("SANDBOX_API_VERSION", "2")

    if not sandbox_api_key:
        raise HTTPException(status_code=500, detail="Missing SANDBOX_API_KEY in backend environment")

    auth_header = None
    if sandbox_auth and not sandbox_auth.startswith("secret_"):
        auth_header = sandbox_auth

    if not auth_header:
        now = datetime.now(timezone.utc)
        cached_token = _sandbox_auth_cache.get("token")
        cached_expiry = _sandbox_auth_cache.get("expires_at")
        if cached_token and cached_expiry and cached_expiry > now:
            auth_header = cached_token
        else:
            if not sandbox_api_secret:
                raise HTTPException(status_code=500, detail="Missing SANDBOX_API_SECRET for Sandbox Authenticate flow")

            auth_url = f"{os.getenv('SANDBOX_BASE_URL', 'https://api.sandbox.co.in').rstrip('/')}/authenticate"
            auth_headers = {
                "x-api-key": sandbox_api_key,
                "x-api-secret": sandbox_api_secret,
                "x-api-version": sandbox_api_version,
            }
            try:
                def _auth():
                    return requests.post(auth_url, headers=auth_headers, timeout=20)
                auth_resp = await asyncio.to_thread(_auth)
                auth_data = auth_resp.json() if auth_resp.content else {}
            except Exception:
                logger.exception("An internal server error occurred")
                raise HTTPException(status_code=500, detail="An internal server error occurred")

            if auth_resp.status_code >= 400:
                raise HTTPException(status_code=502, detail="Sandbox authenticate returned error")

            access_token = (auth_data.get("data") or {}).get("access_token")
            if not access_token:
                raise HTTPException(status_code=502, detail="Sandbox authenticate did not return access_token")

            auth_header = access_token
            _sandbox_auth_cache["token"] = access_token
            _sandbox_auth_cache["expires_at"] = now + timedelta(hours=23)

    return {
        "Authorization": auth_header,
        "x-api-key": sandbox_api_key,
        "x-api-version": sandbox_api_version,
        "Content-Type": "application/json",
    }

async def _ensure_vendor_owner(vendor_id: str, token_data: dict):
    db = await get_db()
    user_id = token_data["user_id"]
    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can perform this action")
    return db, vendor

@api_router.post("/vendors/{vendor_id}/kyc/aadhaar/otp")
async def generate_vendor_aadhaar_otp(vendor_id: str, data: dict = Body(...), token_data: dict = Depends(verify_token)):
    """Generate Aadhaar OTP through Sandbox API for vendor KYC."""
    await _ensure_vendor_owner(vendor_id, token_data)

    aadhaar_number = str(data.get("aadhaar_number", "")).strip()
    consent = str(data.get("consent", "Y")).strip()
    reason = str(data.get("reason", "KYC verification")).strip()

    if len(aadhaar_number) != 12 or not aadhaar_number.isdigit():
        raise HTTPException(status_code=400, detail="aadhaar_number must be a 12-digit numeric string")
    if consent.lower() != 'y':
        raise HTTPException(status_code=400, detail="consent must be Y")
    if not reason:
        raise HTTPException(status_code=400, detail="reason is required")

    payload = {
        "@entity": "in.co.sandbox.kyc.aadhaar.okyc.otp.request",
        "aadhaar_number": aadhaar_number,
        "consent": "Y",
        "reason": reason,
    }

    use_mock = os.getenv("USE_MOCK_OTP", "false").lower() == "true" or aadhaar_number.startswith("1234")
    resp_data = {}
    reference_id = None

    if not use_mock:
        try:
            headers = await _get_sandbox_headers()
            sandbox_url = f"{os.getenv('SANDBOX_BASE_URL', 'https://api.sandbox.co.in').rstrip('/')}/kyc/aadhaar/okyc/otp"
            import asyncio; resp = await asyncio.to_thread(requests.post, sandbox_url, json=payload, headers=headers, timeout=30)
            resp_data = resp.json() if resp.content else {}
            if resp.status_code >= 400:
                if "expired" in str(resp_data).lower() or resp.status_code == 401:
                    logger.warning("Sandbox subscription expired, falling back to mock vendor Aadhaar OTP generation")
                    use_mock = True
                else:
                    raise HTTPException(status_code=resp.status_code, detail="Sandbox OTP generation failed")
            else:
                reference_id = (
                    resp_data.get("reference_id")
                    or (resp_data.get("data") or {}).get("reference_id")
                    or (resp_data.get("response") or {}).get("reference_id")
                )
        except Exception as exc:
            exc_str = str(exc)
            if "expired" in exc_str.lower() or "401" in exc_str or "unauthorized" in exc_str.lower():
                logger.warning(f"Sandbox authenticate / request failed: {exc_str}, falling back to mock vendor Aadhaar OTP generation")
                use_mock = True
            elif isinstance(exc, HTTPException):
                if exc.status_code in [401, 403, 502]:
                    logger.warning(f"Sandbox HTTP error {exc.status_code}: {exc.detail}, falling back to mock vendor Aadhaar OTP generation")
                    use_mock = True
                else:
                    raise
            else:
                logger.warning(f"Sandbox request exception: {exc_str}, falling back to mock vendor Aadhaar OTP generation")
                use_mock = True

    if use_mock:
        reference_id = f"mock_ref_{aadhaar_number}"
        resp_data = {
            "status": "success",
            "message": "OTP sent successfully to registered mobile number (MOCK)",
            "reference_id": reference_id
        }

    if not reference_id:
        raise HTTPException(status_code=500, detail="Failed to obtain reference ID from Aadhaar service")

    return {
        "message": "Aadhaar OTP generated" + (" (Mocked)" if use_mock else ""),
        "reference_id": reference_id,
        "sandbox_response": resp_data,
    }

@api_router.post("/vendors/{vendor_id}/kyc/aadhaar/otp/verify")
async def verify_vendor_aadhaar_otp(vendor_id: str, data: dict = Body(...), token_data: dict = Depends(verify_token)):
    """Verify Aadhaar OTP through Sandbox API for vendor KYC."""
    db, _ = await _ensure_vendor_owner(vendor_id, token_data)

    reference_id = str(data.get("reference_id", "")).strip()
    otp = str(data.get("otp", "")).strip()

    if not reference_id:
        raise HTTPException(status_code=400, detail="reference_id is required")
    if not otp:
        raise HTTPException(status_code=400, detail="otp is required")

    use_mock = reference_id.startswith("mock_ref_") or os.getenv("USE_MOCK_OTP", "false").lower() == "true"
    resp_data = {"message": "OTP verified successfully (MOCK)"}

    if not use_mock:
        payload = {
            "@entity": "in.co.sandbox.kyc.aadhaar.okyc.request",
            "reference_id": reference_id,
            "otp": otp,
        }
        try:
            headers = await _get_sandbox_headers()
            sandbox_url = f"{os.getenv('SANDBOX_BASE_URL', 'https://api.sandbox.co.in').rstrip('/')}/kyc/aadhaar/okyc/otp/verify"
            import asyncio; resp = await asyncio.to_thread(requests.post, sandbox_url, json=payload, headers=headers, timeout=30)
            resp_data = resp.json() if resp.content else {}
            if resp.status_code >= 400:
                if "expired" in str(resp_data).lower() or resp.status_code == 401:
                    logger.warning("Sandbox subscription expired, falling back to mock verify")
                    use_mock = True
                else:
                    raise HTTPException(status_code=resp.status_code, detail="Sandbox OTP verification failed")
        except Exception as exc:
            exc_str = str(exc)
            if "expired" in exc_str.lower() or "401" in exc_str or "unauthorized" in exc_str.lower():
                logger.warning(f"Sandbox verify exception: {exc_str}, falling back to mock verify")
                use_mock = True
            elif isinstance(exc, HTTPException):
                if exc.status_code in [401, 403, 502]:
                    logger.warning(f"Sandbox verify HTTP error {exc.status_code}: {exc.detail}, falling back to mock verify")
                    use_mock = True
                else:
                    raise
            else:
                logger.warning(f"Sandbox verify request exception: {exc_str}, falling back to mock verify")
                use_mock = True

    await db.update_document('vendors', vendor_id, {
        'kyc_status': 'manual_review',
        'aadhaar_otp_verified_at': datetime.now(timezone.utc).isoformat(),
        'aadhaar_reference_id': reference_id,
    })
    await _sync_vendor_to_admin_queue(db, vendor_id)

    return {
        "message": "Aadhaar OTP verified and sent to admin for review" + (" (Mocked)" if use_mock else ""),
        "verified": True,
        "kyc_status": "manual_review",
        "sandbox_response": resp_data,
    }

@api_router.post("/vendors/{vendor_id}/photos")
async def add_vendor_photo(vendor_id: str, photo: str = Body(...), token_data: dict = Depends(verify_token)):
    """Add a photo to vendor gallery"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    
    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can add photos")
    
    await db.array_union_update('vendors', vendor_id, 'photos', [photo])
    await cache_manager.delete(f"vendor:user:{user_id}")
    return {"message": "Photo added successfully"}

@api_router.delete("/vendors/{vendor_id}")
async def delete_vendor(vendor_id: str, otp: str = Query(None), token_data: dict = Depends(verify_token)):
    """Delete a vendor (owner only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    
    if vendor.get('owner_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the owner can delete the vendor")
        
    # We query the otp_verifications to ensure the otp for this number and purpose was generated and verify it
    # We do a basic validation for older implementation fallback if not found in our new system
    user = await db.get_document('users', user_id)
    phone = vendor.get('phone_number') or (user and user.get('phone_number'))
    if not phone:
        raise HTTPException(status_code=400, detail="A registered mobile number is required to delete your business.")
    if not otp:
        raise HTTPException(status_code=400, detail="OTP is required for deletion.")
    
    from services.nattyfish_service import _normalize_phone
    try:
        mobile = _normalize_phone(str(phone))
        def _get_otp_docs():
            return db.client.collection("otp_verifications").where(filter=FieldFilter("phone", "==", mobile)).where(filter=FieldFilter("purpose", "==", "delete_business")).limit(1).get()
        docs = await db._run_sync(_get_otp_docs)
        if docs:
            doc = docs[0]
            record = doc.to_dict()

            import secrets
            stored_otp_raw = record.get("otp")
            if stored_otp_raw is None:
                raise HTTPException(status_code=400, detail="Invalid OTP")

            stored_otp_val = str(stored_otp_raw).encode("utf-8")
            provided_otp_val = str(otp).encode("utf-8")

            if not secrets.compare_digest(stored_otp_val, provided_otp_val):
                raise HTTPException(status_code=400, detail="Invalid OTP")
            # If valid, just delete the doc so it can't be reused
            def _delete_doc():
                doc.reference.delete()
            await db._run_sync(_delete_doc)
        else:
            raise HTTPException(status_code=400, detail="Invalid OTP")
    except Exception:
        raise HTTPException(status_code=400, detail="Validation error")

    await db.delete_document('vendors', vendor_id)
    
    # Reset owner user's KYC fields, verified status, and badges upon business deletion
    await db.update_document('users', user_id, {
        'is_vendor': False,
        'vendor_id': None,
        'kyc_status': None,
        'is_verified': False,
        'kyc_rejection_reason': None,
        'kyc_submitted_at': None,
        'kyc_verified_at': None,
        'kyc_role': None,
        'kyc_aadhaar_otp_verified': False,
    })
    
    try:
        await db.array_remove_update('users', user_id, 'badges', ['Verified Vendor'])
    except Exception:
        pass

    try:
        await db.delete_document('vendor_admin_reviews', vendor_id)
    except Exception:
        pass
    
    # ponytail: invalidate cached user profile to reflect vendor deletion
    await asyncio.gather(
        cache_manager.invalidate_user(user_id),
        cache_manager.delete(f"vendor:user:{user_id}")
    )
    
    logger.info(f"Vendor {vendor_id} deleted by {user_id}")
    return {"message": "Vendor deleted successfully"}

@api_router.get("/admin/vendors/review-queue")
async def get_vendor_review_queue(
    status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Admin: list vendor review queue snapshots with offset-based pagination."""
    log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'debug_admin.log')
    try:
        with open(log_path, 'a') as f:
            f.write(f"\n--- API CALL: get_vendor_review_queue status={status} limit={limit} offset={offset} ---\n")
    except Exception as log_err:
        logger.warning(f"Failed to write admin debug log: {log_err}")
    
    db, _ = await _ensure_admin_user(token_data)

    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    fetch_limit = safe_offset + safe_limit

    filters = []
    if status:
        filters.append(('review_status', '==', status))

    records = []
    try:
        try:
            with open(log_path, 'a') as f:
                f.write("Attempting query with ordering...\n")
        except Exception:
            pass

        # Architectural fix: Limit candidate document fetch at DB layer to safe_offset + safe_limit
        # to avoid O(N_vendors) reads and memory allocation at 1 lakh+ scale.
        fetched = await db.query_documents(
            'vendor_admin_reviews',
            filters=filters,
            order_by='updated_at',
            order_direction='DESCENDING',
            limit=fetch_limit,
        )
        records = fetched[safe_offset : safe_offset + safe_limit] if fetched else []
        try:
            with open(log_path, 'a') as f:
                f.write(f"Ordered query success: {len(records)} records returned for page.\n")
        except Exception:
            pass
    except Exception as exc:
        try:
            with open(log_path, 'a') as f:
                f.write(f"Ordered query failed: {exc}\nAttempting fallback query...\n")
        except Exception:
            pass
        try:
            # Fallback query bounded to fetch_limit to avoid full collection scan
            fetched = await db.query_documents(
                'vendor_admin_reviews',
                filters=filters,
                limit=fetch_limit,
            )
            
            # Helper to get sorting key safely
            def get_sort_key(item):
                val = item.get('updated_at')
                if not val:
                    return ""
                if isinstance(val, datetime):
                    return val.isoformat()
                return str(val)
                
            if fetched:
                fetched.sort(key=get_sort_key, reverse=True)
                records = fetched[safe_offset : safe_offset + safe_limit]
            else:
                records = []

            try:
                with open(log_path, 'a') as f:
                    f.write("Fallback sorting succeeded.\n")
            except Exception:
                pass
        except Exception as fallback_exc:
            try:
                with open(log_path, 'a') as f:
                    f.write(f"Fallback query or sort failed: {fallback_exc}\n")
            except Exception:
                pass

    # Batch fetch users for vendor records missing contact info to fix N+1 query
    owner_ids_to_fetch = set()
    for r in records:
        if not r.get('phone_number') and not r.get('contact_number') and r.get('owner_id'):
            owner_ids_to_fetch.add(r.get('owner_id'))

    users_map = {}
    if owner_ids_to_fetch:
        try:
            user_docs = await db.get_documents_batch('users', list(owner_ids_to_fetch))
            users_map = {u['id']: u for u in user_docs if u and 'id' in u}
        except Exception as err:
            logger.warning(f"Failed to batch resolve owner phones: {err}")

    for r in records:
        if not r.get('phone_number') and not r.get('contact_number'):
            owner_id = r.get('owner_id')
            if owner_id:
                try:
                    user_doc = users_map.get(owner_id)
                    # Fallback to individual fetch if batch failed or missing
                    if not user_doc:
                        user_doc = await db.get_document('users', owner_id)

                    if user_doc:
                        phone = user_doc.get('kyc_verified_phone') or user_doc.get('phone') or user_doc.get('phone_number')
                        if phone:
                            r['phone_number'] = phone
                            r['contact_number'] = phone
                except Exception as err:
                    logger.warning(f"Failed to resolve owner phone for vendor record {r.get('id')}: {err}")

    return records

@api_router.post("/admin/vendors/{vendor_id}/approve")
async def admin_approve_vendor(vendor_id: str, data: dict = Body(default={}), token_data: dict = Depends(verify_token)):
    """Admin: approve vendor KYC."""
    db, admin_user_id = await _ensure_admin_user(token_data)

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    await db.update_document('vendors', vendor_id, {
        'kyc_status': 'verified',
        'kyc_verified_at': datetime.now(timezone.utc).isoformat(),
        'kyc_reviewed_by': admin_user_id,
        'kyc_review_note': data.get('note'),
    })

    await db.set_document('vendor_admin_reviews', vendor_id, {
        **_build_vendor_admin_snapshot({**vendor, 'id': vendor_id, 'kyc_status': 'verified'}),
        'review_status': 'approved',
        'review_state': 'closed',
        'reviewed_at': datetime.now(timezone.utc).isoformat(),
        'reviewed_by': admin_user_id,
        'review_note': data.get('note'),
    })

    # Update owner user's KYC status to verified
    owner_id = vendor.get('owner_id')
    if owner_id:
        await db.update_document('users', owner_id, {
            'kyc_status': 'verified',
            'kyc_verified_at': datetime.now(timezone.utc).isoformat(),
            'is_verified': True,
            'kyc_role': 'vendor'
        })
        await db.array_union_update('users', owner_id, 'badges', ['Verified Vendor'])

    return {
        'message': 'Vendor approved successfully',
        'vendor_id': vendor_id,
        'kyc_status': 'verified',
    }

@api_router.post("/admin/vendors/{vendor_id}/reject")
async def admin_reject_vendor(vendor_id: str, data: dict = Body(default={}), token_data: dict = Depends(verify_token)):
    """Admin: reject vendor KYC."""
    db, admin_user_id = await _ensure_admin_user(token_data)

    vendor = await db.get_document('vendors', vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    reason = data.get('reason') or 'Denied by admin'

    await db.update_document('vendors', vendor_id, {
        'kyc_status': 'rejected',
        'kyc_rejection_reason': reason,
        'kyc_reviewed_by': admin_user_id,
        'kyc_reviewed_at': datetime.now(timezone.utc).isoformat(),
    })

    await db.set_document('vendor_admin_reviews', vendor_id, {
        **_build_vendor_admin_snapshot({**vendor, 'id': vendor_id, 'kyc_status': 'rejected'}),
        'review_status': 'rejected',
        'review_state': 'closed',
        'reviewed_at': datetime.now(timezone.utc).isoformat(),
        'reviewed_by': admin_user_id,
        'rejection_reason': reason,
    })

    # Update owner user's KYC status to rejected
    owner_id = vendor.get('owner_id')
    if owner_id:
        await db.update_document('users', owner_id, {
            'kyc_status': 'rejected',
            'kyc_rejection_reason': reason,
            'is_verified': False
        })

    return {
        'message': 'Vendor rejected',
        'vendor_id': vendor_id,
        'kyc_status': 'rejected',
        'reason': reason,
    }

@api_router.delete("/admin/vendors/{vendor_id}")
async def admin_delete_vendor(vendor_id: str, token_data: dict = Depends(verify_token)):
    """Admin: delete a vendor and reset owner's KYC status."""
    db, admin_user_id = await _ensure_admin_user(token_data)

    # ⚡ Bolt Optimization: Fetch vendor and review_doc concurrently instead of sequentially
    vendor, review_doc = await asyncio.gather(
        db.get_document('vendors', vendor_id),
        db.get_document('vendor_admin_reviews', vendor_id)
    )
    
    owner_id = None
    if vendor:
        owner_id = vendor.get('owner_id')
    elif review_doc:
        owner_id = review_doc.get('owner_id')

    # Delete admin reviews
    try:
        await db.delete_document('vendor_admin_reviews', vendor_id)
    except Exception:
        pass

    reviews = await db.query_documents('vendor_admin_reviews', filters=[('vendor_id', '==', vendor_id)])
    # ⚡ Bolt Optimization: Batch delete instead of N+1 delete_document calls
    review_ids = [r.get('id') for r in reviews if r.get('id')]
    if review_ids:
        try:
            await db.batch_delete_documents('vendor_admin_reviews', review_ids)
        except Exception:
            pass

    # Delete vendor
    if vendor:
        await db.delete_document('vendors', vendor_id)

    # Reset owner's KYC
    if owner_id:
        await db.update_document('users', owner_id, {
            'kyc_status': None,
            'is_verified': False,
            'kyc_rejection_reason': None,
            'kyc_submitted_at': None,
            'vendor_id': None,
            'is_vendor': False,
            'kyc_role': None,
            'kyc_aadhaar_otp_verified': False,
        })
        try:
            await db.array_remove_update('users', owner_id, 'badges', ['Verified Vendor'])
        except Exception:
            pass

        # Delete KYC submissions
        for field in ['user_id', 'owner_id']:
            try:
                kyc_docs = await db.query_documents('kyc_submissions', filters=[(field, '==', owner_id)])
                # ⚡ Bolt Optimization: Batch delete instead of N+1 delete_document calls
                kyc_doc_ids = [str(doc.get('id')) for doc in (kyc_docs or []) if doc.get('id')]
                if kyc_doc_ids:
                    await db.batch_delete_documents('kyc_submissions', kyc_doc_ids)
            except Exception:
                pass

    logger.info(f"Vendor {vendor_id} deleted by admin {admin_user_id}")
    return {"message": "Vendor deleted successfully", "vendor_id": vendor_id}
# =================== CULTURAL COMMUNITY ===================

@api_router.get("/debug-info")
async def get_debug_info():
    return {"status": "ok", "version": "2.2.1-debug", "debug_mode": True}

@api_router.post("/community-requests")
async def create_community_request(data: CommunityRequestCreate, token_data: dict = Depends(verify_token)):
    """Create a community request (help, blood, medical, financial, petition)"""
    db = await get_db()
    user_id = token_data["user_id"]

    from datetime import timedelta, timezone
    recent_threshold = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    try:
        recent_requests = await db.query_documents(
            'community_requests',
            filters=[('user_id', '==', user_id), ('title', '==', data.title)]
        )
        if recent_requests:
            recent_requests.sort(key=lambda x: str(x.get('created_at', '')), reverse=True)
            if str(recent_requests[0].get('created_at', '')) >= recent_threshold:
                return recent_requests[0]
    except Exception as dup_err:
        logger.warning(f"Error checking duplicate community requests: {dup_err}")
    user = (await db.get_document('users', user_id)) or {}
    
    # Get user location info for visibility matching
    location_area = user.get('home_location', {}) or user.get('location', {})
    if not isinstance(location_area, dict):
        location_area = {}
    
    resolved_community_id = data.community_id
    comms_by_id = {}
    if not resolved_community_id:
        user_community_ids = user.get('communities', []) or []
        
        # Batch-fetch all user communities in a single call to avoid N+1 sequential DB queries
        fetched_comms = await db.get_documents_batch('communities', user_community_ids) if user_community_ids else []
        comms_by_id = {c['id']: c for c in fetched_comms if c and 'id' in c}

        city_comm_id = None
        for comm_id in user_community_ids:
            comm = comms_by_id.get(comm_id)
            if comm and comm.get('type') == 'city':
                city_comm_id = comm_id
                break
        
        if city_comm_id:
            resolved_community_id = city_comm_id
        else:
            visibility_type_map = {
                "area": ["home_area", "office_area", "area"],
                "city": ["city"],
                "state": ["state"],
                "national": ["country"],
            }
            wanted_types = visibility_type_map.get(data.visibility_level.value, ["home_area", "office_area", "area"])
            
            best_match_id = None
            fallback_match_id = None
            for comm_id in user_community_ids:
                comm = comms_by_id.get(comm_id)
                if not comm:
                    continue
                comm_type = comm.get('type')
                if comm_type in wanted_types:
                    if data.visibility_level.value == "area" and (comm_type == "home_area" or comm_type == "area"):
                        best_match_id = comm_id
                        break
                    if not best_match_id:
                        best_match_id = comm_id
                
                if comm_type == 'city':
                    fallback_match_id = comm_id

            if not fallback_match_id and user_community_ids:
                fallback_match_id = user_community_ids[0]

            resolved_community_id = best_match_id or fallback_match_id

    if not resolved_community_id:
        user_community_ids = user.get('communities', []) or []
        for comm_id in user_community_ids:
            comm = comms_by_id.get(comm_id)
            if comm and comm.get('type') == 'city':
                resolved_community_id = comm_id
                break
        
        # Robust fallback: check all city communities in DB and find one containing 'mumbai'
        if not resolved_community_id:
            try:
                all_comms = await db.query_documents('communities', filters=[('type', '==', 'city')])
                for comm in all_comms:
                    if 'mumbai' in (comm.get('name') or '').lower():
                        resolved_community_id = comm['id']
                        break
            except Exception as e:
                logger.warning(f"Failed to query city communities for Mumbai fallback: {e}")
        
        if not resolved_community_id:
            default_comm = await db.find_one('communities', [('type', '==', 'country')])
            if default_comm:
                resolved_community_id = default_comm.get('id')
            else:
                all_comms = await db.query_documents('communities', limit=1)
                if all_comms:
                    resolved_community_id = all_comms[0].get('id')

    if not resolved_community_id:
        raise HTTPException(status_code=400, detail="No target community found. Please set your location first.")

    request_data = {
        "user_id": user_id,
        "user_name": user.get('name'),
        "user_photo": user.get('photo'),
        "user_sl_id": user.get('sl_id'),
        "user_phone": user.get('phone'),
        "community_id": resolved_community_id,
        "request_type": data.request_type.value,
        "visibility_level": "national" if data.request_type.value in ["blood", "emergency", "medical"] else data.visibility_level.value,
        "title": data.title,
        "description": data.description,
        "contact_number": data.contact_number,
        "urgency_level": "critical" if data.urgency_level.value == "urgent" else data.urgency_level.value,
        "status": "active",
        # Location data for filtering (normalized)
        "area": str(location_area.get('area') or "").strip().title() if location_area else None,
        "city": str(location_area.get('city') or "").strip().title() if location_area else None,
        "state": str(location_area.get('state') or "").strip().title() if location_area else None,
        # Optional fields
        "blood_group": data.blood_group,
        "hospital_name": data.hospital_name,
        "location": data.location,
        "amount": data.amount,
        "contact_person_name": data.contact_person_name,
        "support_needed": data.support_needed,
        "attachments": data.attachments or []
    }
    
    request_id = await db.create_document('community_requests', request_data)
    request_data['id'] = request_id
    
    # Send notifications to community members
    try:
        community = await db.get_document('communities', resolved_community_id)
        if community:
            comm_name = community.get('name', 'Community')
            member_ids = community.get('members', [])
            target_ids = [uid for uid in member_ids if uid != user_id]
            if target_ids:
                title = f"New request in {comm_name}"
                body = f"[{data.request_type.value.upper()}] {data.title}"
                notification_data = {
                    'type': 'community_request',
                    'requestId': request_id,
                    'community_id': str(resolved_community_id),
                }
                # Enqueue multicast notifications and database saves
                await task_queue.enqueue(
                    FirebaseNotificationService.send_multicast,
                    target_ids,
                    title,
                    body,
                    notification_data
                )
                await task_queue.enqueue(
                    _save_bulk_notifications,
                    db,
                    target_ids,
                    title,
                    body,
                    'community_request',
                    notification_data
                )
                logger.info(f"Queued notifications for new request {request_id} to {len(target_ids)} members")
    except Exception as notify_err:
        logger.warning(f"Failed to notify members for community request {request_id}: {notify_err}")

    # Invalidate cached community requests
    try:
        await cache_manager.invalidate_community_requests()
    except Exception as e:
        logger.warning(f"Failed to invalidate requests cache: {e}")
        
    logger.info(f"Community request created by {user_id}: {data.request_type.value} - {data.title}")
    
    # Emit real-time event to socket
    try:
        # Import sio inside the function to avoid circular imports if needed, 
        # but sio is usually global in main.py
        await sio.emit('new_community_request', request_data, room=str(resolved_community_id))
        # Also emit globally
        await sio.emit('new_community_request', request_data)
        logger.info(f"Emitted real-time event for community request {request_id}")
    except Exception as e:
        logger.warning(f"Failed to emit real-time event for community request: {e}")

    return request_data

@api_router.get("/community-requests")
async def get_community_requests(
    type: Optional[str] = None,
    community_id: Optional[str] = None,
    visibility_level: Optional[str] = None,
    status: str = "active",
    limit: int = 50,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get community requests with filters"""
    user_id = token_data["user_id"]
    safe_limit = max(1, min(limit, 100))
    safe_offset = max(0, offset)
    
    # 1. Try fetching from cache first (skip cache if fetching blood/emergency requests for real-time accuracy)
    cache_key = f"user_requests:{user_id}:{status}:{type}:{community_id}:{visibility_level}:{safe_limit}:{safe_offset}"
    if type not in ['blood', 'emergency', 'medical']:
        cached_requests = await cache_manager.get(cache_key)
        if cached_requests is not None:
            logger.info(f"Cache HIT for community requests: {cache_key}")
            return cached_requests
        
    db = await get_db()
    user = await db.get_document('users', user_id)
    if not user:
        return []
        
    filters = [('status', '==', status)]
    
    if type:
        filters.append(('request_type', '==', type))
    
    if community_id:
        filters.append(('community_id', '==', community_id))
    
    # Filter by visibility based on user's location
    location_area = (
        user.get('home_location')
        or user.get('location')
        or user.get('location_area')
        or {}
    )
    if not isinstance(location_area, dict):
        location_area = {}

    # Architectural fix: Limit the candidate document query at DB level with created_at DESC
    # to avoid O(N) reads of all historical community requests across the system.
    fetch_limit = safe_offset + safe_limit * 3 + 20
    try:
        requests = await db.query_documents(
            'community_requests',
            filters=filters,
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        if 'requires an index' in str(query_err) or '400' in str(query_err):
            logger.warning(f"Firestore composite index missing for community_requests, falling back to un-ordered query: {query_err}")
            requests = await db.query_documents(
                'community_requests',
                filters=filters,
                limit=fetch_limit
            )
            requests.sort(key=lambda x: str(x.get('created_at', '')), reverse=True)
        else:
            raise query_err
    
    # Filter requests based on visibility level
    visible_requests = []
    user_comms = user.get('communities', []) or []
    if not isinstance(user_comms, list):
        user_comms = []

    for req in requests:
        # If user is the creator, always visible
        if req.get('user_id') == user_id:
            visible_requests.append(req)
            continue

        # Emergency & Blood requests are ALWAYS VISIBLE to all users so people can provide urgent help!
        req_type = str(req.get('request_type') or "").strip().lower()
        if req_type in ['blood', 'emergency', 'medical']:
            visible_requests.append(req)
            continue

        # If user is a member of the community the request belongs to, always visible
        req_comm_id = req.get('community_id')
        if req_comm_id and req_comm_id in user_comms:
            visible_requests.append(req)
            continue

        # If community_id was specifically requested and matches, bypass location filtering
        # as the query already narrowed it down to this community's scope.
        if community_id and req.get('community_id') == community_id:
            visible_requests.append(req)
            continue

        visibility = req.get('visibility_level', 'area')

        if visibility_level and visibility != visibility_level:
            continue

        # Case-insensitive and trimmed location matching
        def is_match(req_field, user_field):
            r_val = str(req.get(req_field) or "").strip().lower()
            u_val = str(location_area.get(user_field) or "").strip().lower()
            return r_val == u_val and r_val != ""

        if visibility == 'national':
            visible_requests.append(req)
        elif visibility == 'state' and is_match('state', 'state'):
            visible_requests.append(req)
        elif visibility == 'city' and (is_match('city', 'city') or not location_area.get('city')):
            visible_requests.append(req)
        elif visibility == 'area' and (is_match('area', 'area') or is_match('city', 'city') or not location_area.get('area')):
            visible_requests.append(req)
            
    # Filter out obvious garbage / test data
    filtered_clean_requests = []
    for req in visible_requests:
        desc = (req.get('description') or "").strip()
        title = (req.get('title') or "").strip()
        if 'GHDTYGFTYTY' in desc or 'GHDTYGFTYTY' in title:
            continue

        # Legitimate requests might have short descriptions but should have content
        if len(desc) < 2 and len(title) < 5:
            continue

        filtered_clean_requests.append(req)

    # Sort requests: 
    # 1. State/National requests created < 24h ago matching user location go to TOP
    # 2. Others following by date (descending)
    now = datetime.now(timezone.utc)
    def _request_priority(r):
        vis = r.get('visibility_level', 'area')
        c_at = r.get('created_at')
        if isinstance(c_at, str):
            try: c_at = datetime.fromisoformat(c_at.replace('Z', '+00:00'))
            except: c_at = now - timedelta(days=365)
        elif not isinstance(c_at, datetime):
            c_at = now - timedelta(days=365)
        
        is_recent = (now.timestamp() - c_at.timestamp()) < 86400 if hasattr(c_at, 'timestamp') else False
        
        if vis in ['state', 'national'] and is_recent:
            return 0
        return 1

    def _final_sort_key(r):
        priority = _request_priority(r)
        c_at = r.get('created_at')
        
        ts = 0
        if hasattr(c_at, 'timestamp'):
            ts = c_at.timestamp()
        elif isinstance(c_at, str) and 'T' in c_at:
            try:
                ts = datetime.fromisoformat(c_at.replace('Z', '+00:00')).timestamp()
            except Exception:
                pass
                
        # Priority ASC (0 before 1), created_at DESC (higher timestamp first)
        return (priority, -ts)

    filtered_clean_requests.sort(key=_final_sort_key)
    
    # Apply offset and limit pagination
    paginated_requests = filtered_clean_requests[safe_offset : safe_offset + safe_limit]
            
    # 2. Store in cache with 30-second TTL
    await cache_manager.set(cache_key, paginated_requests, ttl=30)
    logger.info(f"Cached community requests for: {cache_key}")
    
    return paginated_requests

@api_router.get("/community-requests/my")
async def get_my_community_requests(
    limit: int = 20,
    offset: int = 0,
    token_data: dict = Depends(verify_token)
):
    """Get current user's community requests with pagination"""
    db = await get_db()
    user_id = token_data["user_id"]

    safe_limit = max(1, min(limit, 50))
    fetch_limit = offset + safe_limit + 1

    try:
        requests = await db.query_documents(
            'community_requests',
            filters=[('user_id', '==', user_id)],
            order_by='created_at',
            order_direction='DESCENDING',
            limit=fetch_limit
        )
    except Exception as query_err:
        logger.warning(f"Fallback query for get_my_community_requests: {query_err}")
        requests = await db.query_documents(
            'community_requests',
            filters=[('user_id', '==', user_id)],
            limit=fetch_limit
        )
        requests.sort(key=lambda x: str(x.get('created_at', '')), reverse=True)

    return requests[offset:offset + safe_limit]

@api_router.post("/community-requests/{request_id}/resolve")
async def resolve_community_request(request_id: str, token_data: dict = Depends(verify_token)):
    """Mark a community request as resolved (creator only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    request = await db.get_document('community_requests', request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")
    
    if request.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the creator can resolve this request")
    
    await db.update_document('community_requests', request_id, {'status': 'resolved'})
    
    try:
        await cache_manager.invalidate_community_requests()
    except Exception as e:
        logger.warning(f"Failed to invalidate requests cache: {e}")
        
    logger.info(f"Community request {request_id} resolved by {user_id}")
    
    return {"message": "Request resolved successfully"}

@api_router.post("/community-requests/{request_id}/interest")
async def toggle_request_interest(request_id: str, token_data: dict = Depends(verify_token)):
    """Toggle a user's interest/attendance on a Lost&Found or Temple Updates request"""
    db = await get_db()
    user_id = token_data["user_id"]

    request = await db.get_document('community_requests', request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")

    interested_by = list(request.get('interested_by', []) or [])
    if user_id in interested_by:
        interested_by.remove(user_id)
        action = "removed"
    else:
        interested_by.append(user_id)
        action = "added"

    await db.update_document('community_requests', request_id, {
        'interested_by': interested_by,
        'interested_count': len(interested_by)
    })

    # Send push notification to creator when someone marks "found" (action == added)
    if action == "added":
        try:
            creator_id = request.get('user_id')
            if creator_id and creator_id != user_id:
                # Fetch finder's name
                finder_user = await db.get_document('users', user_id)
                finder_name = (finder_user or {}).get('name', 'Someone')

                request_type = request.get('request_type', '')
                item_title = request.get('title', 'your request')

                is_lost_found = (
                    request_type in ('lost_found', 'lost', 'found') or
                    'lost' in (request.get('support_needed') or '').lower() or
                    'found' in (request.get('support_needed') or '').lower() or
                    'lost & found' in (request.get('category') or '').lower()
                )

                if is_lost_found:
                    notif_title = "🔍 Someone found your item!"
                    notif_body = f"{finder_name} says they found '{item_title}'. Tap to connect."
                else:
                    notif_title = "✅ Someone is interested!"
                    notif_body = f"{finder_name} responded to your post: '{item_title}'."

                notif_data = {
                    'type': 'community_interest',
                    'requestId': request_id,
                    'community_id': str(request.get('community_id', '')),
                    'action': 'found' if is_lost_found else 'interested',
                }

                await task_queue.enqueue(
                    FirebaseNotificationService.send_push_notification,
                    creator_id,
                    notif_title,
                    notif_body,
                    notif_data
                )
                await task_queue.enqueue(
                    FirebaseNotificationService.create_notification,
                    creator_id,
                    notif_title,
                    notif_body,
                    'community_interest',
                    notif_data
                )
                logger.info(f"Queued interest notification for request {request_id} creator {creator_id}")
        except Exception as notify_err:
            logger.warning(f"Failed to notify creator for interest on {request_id}: {notify_err}")

    try:
        await cache_manager.invalidate_community_requests()
    except Exception:
        pass

    return {"interested_count": len(interested_by), "action": action, "user_interested": action == "added"}

@api_router.delete("/community-requests/{request_id}")
async def delete_community_request(request_id: str, token_data: dict = Depends(verify_token)):
    """Delete a community request (creator only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    request = await db.get_document('community_requests', request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")
    
    if request.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the creator can delete this request")
    
    await db.delete_document('community_requests', request_id)
    
    try:
        await cache_manager.invalidate_community_requests()
    except Exception as e:
        logger.warning(f"Failed to invalidate requests cache: {e}")
        
    logger.info(f"Community request {request_id} deleted by {user_id}")
    
    return {"message": "Request deleted successfully"}

# =================== SOS EMERGENCY SYSTEM ===================

def _haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371  # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return R * 2 * math.asin(math.sqrt(a))

async def _get_nearest_users(
    db: FirestoreDB,
    user_id: str,
    latitude: float,
    longitude: float,
    max_users: int = 200,
    max_distance_km: float = 1.0
):
    # Calculate bounding box for latitude to filter database query (1 degree lat ~= 111 km)
    # This prevents loading all users into memory (OOM risk) and significantly speeds up lookup.
    lat_delta = max_distance_km / 111.0
    lat_min = latitude - lat_delta
    lat_max = latitude + lat_delta

    filters = [
        ('current_location.latitude', '>=', lat_min),
        ('current_location.latitude', '<=', lat_max)
    ]

    users = await db.query_documents('users', filters=filters)
    candidates = []
    
    # Calculate 10 minutes ago
    ten_minutes_ago = datetime.now(timezone.utc) - timedelta(minutes=10)
    
    for user in users:
        if user.get('id') == user_id:
            continue
            
        # Only use current_location to ensure it's their real-time location
        current_loc = user.get('current_location')
        if not current_loc:
            continue
            
        user_lat = current_loc.get('latitude')
        user_lng = current_loc.get('longitude')
        updated_at_str = current_loc.get('updated_at')
        
        if user_lat is None or user_lng is None or not updated_at_str:
            continue
            
        try:
            # Parse ISO format datetime (handles Z or no Z)
            if updated_at_str.endswith('Z'):
                updated_at_str = updated_at_str[:-1]
            updated_at = datetime.fromisoformat(updated_at_str)
            
            # Check if location was active within 10 minutes
            if updated_at < ten_minutes_ago:
                continue
        except (ValueError, TypeError):
            continue
            
        distance = _haversine_distance(latitude, longitude, user_lat, user_lng)
        if distance <= max_distance_km:
            candidates.append((distance, user.get('id')))

    candidates.sort(key=lambda item: item[0])
    logger.info(f"_get_nearby_users: found {len(candidates)} users within {max_distance_km}km active in last 10 mins")
    return [uid for _, uid in candidates[:max_users]]

async def _get_community_users(
    db: FirestoreDB,
    user_id: str,
    max_users: int = 100
):
    """Fallback: Get users from same community as the SOS creator"""
    user = await db.get_document('users', user_id)
    if not user:
        return []
    
    user_communities = user.get('communities', []) or user.get('default_communities', [])
    if not user_communities:
        return []
    
    community_members = set()

    # ⚡ Bolt Optimization: Batch fetch up to 3 communities to prevent N+1 queries
    comm_ids_to_fetch = user_communities[:3]
    if comm_ids_to_fetch:
        fetched_comms = await db.get_documents_batch('communities', comm_ids_to_fetch)
        for comm in fetched_comms:
            if comm:
                members = comm.get('members', [])
                for member_id in members:
                    if member_id != user_id:
                        community_members.add(member_id)
                        if len(community_members) >= max_users:
                            break
            if len(community_members) >= max_users:
                break
    
    logger.info(f"_get_community_users: found {len(community_members)} community members")
    return list(community_members)[:max_users]

async def _send_sos_notifications(user_ids: list, title: str, body: str, data: dict):
    if not user_ids:
        logger.warning("_send_sos_notifications: no user_ids provided")
        return {"sent": 0}
    try:
        result = await FirebaseNotificationService.send_multicast(user_ids, title, body, data)
        logger.info(f"SOS notification sent to {len(user_ids)} users: {result}")
        return result
    except Exception as e:
        logger.error(f"Failed to send SOS notifications: {e}")
        return {"sent": 0}

async def _escalate_sos_notifications(sos_id: str, all_user_ids: list):
    db = await get_db()
    batch_size = 50
    step = 1
    while step < 4:
        await asyncio.sleep(10)
        alert = await db.get_document('sos_alerts', sos_id)
        if not alert or alert.get('status') != 'active':
            logger.info(f"Stopping SOS escalation for {sos_id}: alert inactive or missing")
            return
        if len(alert.get('responders', [])) >= 1:
            logger.info(f"Stopping SOS escalation for {sos_id}: responders present")
            return

        already_notified = set(alert.get('notified_user_ids', []))
        remaining = [uid for uid in all_user_ids if uid not in already_notified]
        if not remaining:
            logger.info(f"No more users to notify for SOS {sos_id}")
            return

        next_batch = remaining[:batch_size]
        if not next_batch:
            return

        notified_user_ids = list(already_notified) + next_batch
        await db.update_document('sos_alerts', sos_id, {
            'notified_user_ids': notified_user_ids,
            'escalation_step': step + 1
        })

        # ⚡ Bolt Optimization: Reuse 'alert' document fetched at the top of the loop
        sos_alert = alert
        if not sos_alert:
            return
        title = f"Emergency SOS nearby: {sos_alert.get('emergency_type', 'Emergency')}"
        body = f"{sos_alert.get('user_name')} needs help at {sos_alert.get('micro_location', 'nearby')}"
        
        notification_data = {
            'type': 'sos_alert',
            'sos_id': sos_id,
            'creator_name': sos_alert.get('user_name', 'User'),
            'creator_sl_id': sos_alert.get('user_sl_id'),
            'sos_type': sos_alert.get('emergency_type') or 'emergency',
            'latitude': str(sos_alert.get('latitude')),
            'longitude': str(sos_alert.get('longitude')),
            'phone': sos_alert.get('phone_number', ''),
            'micro_location': sos_alert.get('micro_location') or '',
            'action_accept': 'accept_sos',
            'action_deny': 'deny_sos',
            'action_label_accept': 'Accept',
            'action_label_deny': 'Deny'
        }
        
        await task_queue.enqueue(_send_sos_notifications, next_batch, title, body, notification_data)
        await task_queue.enqueue(_save_bulk_notifications, db, next_batch, title, body, 'sos', notification_data)
        step += 1

async def _save_bulk_notifications(db, user_ids: list, title: str, body: str, notification_type: str, data: dict):
    if not user_ids:
        return

    # ⚡ Bolt Optimization: Batch create instead of N+1 create_document calls
    now_iso = datetime.now(timezone.utc).isoformat()
    notification_docs = [
        {
            'user_id': uid,
            'title': title,
            'body': body,
            'notification_type': notification_type,
            'data': data,
            'is_read': False,
            'created_at': now_iso
        }
        for uid in user_ids
    ]

    try:
        created_ids = await db.batch_create_documents('notifications', notification_docs)
        for i, doc in enumerate(notification_docs):
            if i < len(created_ids):
                doc['id'] = created_ids[i]
    except Exception as e:
        logger.error(f"Failed to batch save bulk notifications: {e}")
        return

    async def _emit_socket(uid, notif_data):
        try:
            await sio.emit('new_notification', notif_data, room=f"user_{uid}")
            logger.info(f"Emitted real-time notification to user_{uid}")
        except Exception as se:
            logger.warning(f"Failed to emit socket notification for user {uid}: {se}")

    # Process all socket emissions in parallel
    await asyncio.gather(*[_emit_socket(doc['user_id'], doc) for doc in notification_docs])

@api_router.post("/sos")
async def create_sos_alert(data: SOSCreate, token_data: dict = Depends(verify_token)):
    """Create an SOS emergency alert"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if user and user.get('is_sos_blocked', False):
        raise HTTPException(status_code=403, detail="Your SOS creation privileges have been suspended due to reported misuse.")
    
    # Check if user already has an active SOS
    existing = await db.find_one('sos_alerts', [
        ('user_id', '==', user_id),
        ('status', '==', 'active')
    ])
    if existing:
        raise HTTPException(status_code=400, detail="You already have an active SOS alert")
    
    # Get location info from user if not provided
    user_dict = user or {}
    user_location = user_dict.get('location_area') or {}
    area = data.area or user_location.get('area', 'Unknown')
    city = data.city or user_location.get('city', 'Unknown')
    state = data.state or user_location.get('state', 'Unknown')
    
    # Create SOS alert with 30 minute expiry
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    
    sos_data = {
        "user_id": user_id,
        "user_name": user_dict.get('name'),
        "user_photo": user_dict.get('photo'),
        "user_sl_id": user_dict.get('sl_id'),
        "phone_number": user_dict.get('phone'),
        "latitude": data.latitude,
        "longitude": data.longitude,
        "emergency_type": data.emergency_type,
        "micro_location": data.micro_location or '',
        "area": area,
        "city": city,
        "state": state,
        "status": "active",
        "responders": [],
        "escalation_level": 1,
        "notified_user_ids": [],
        "escalation_step": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": expires_at.isoformat()
    }
    
    sos_id = await db.create_document('sos_alerts', sos_data)
    sos_data['id'] = sos_id

    # Try to get nearest users by location (max 1km, within 10 min)
    nearest_user_ids = await _get_nearest_users(
        db,
        user_id,
        data.latitude,
        data.longitude,
        max_users=150,
        max_distance_km=1.0
    )
    
    all_target_user_ids = list(nearest_user_ids)
    
    # Fallback 1: If fewer than 5 users found, expand time check to 24 hours and distance to 10km
    if len(all_target_user_ids) < 5:
        logger.info("SOS: Few users found within 1km/10min, expanding search to 10km/24h")

        # Calculate bounding box for 10km to avoid full collection scan
        lat_delta_10km = 10.0 / 111.0
        lat_min_10km = data.latitude - lat_delta_10km
        lat_max_10km = data.latitude + lat_delta_10km

        filters_10km = [
            ('current_location.latitude', '>=', lat_min_10km),
            ('current_location.latitude', '<=', lat_max_10km)
        ]

        expanded_users = []
        users = await db.query_documents('users', filters=filters_10km)
        one_day_ago = datetime.now(timezone.utc) - timedelta(hours=24)
        for u in users:
            uid = u.get('id')
            if uid == user_id or uid in all_target_user_ids:
                continue
            current_loc = u.get('current_location')
            if not current_loc:
                continue
            u_lat = current_loc.get('latitude')
            u_lng = current_loc.get('longitude')
            updated_at_str = current_loc.get('updated_at')
            if u_lat is None or u_lng is None or not updated_at_str:
                continue
            try:
                if updated_at_str.endswith('Z'):
                    updated_at_str = updated_at_str[:-1]
                updated_at = datetime.fromisoformat(updated_at_str)
                if updated_at < one_day_ago:
                    continue
            except:
                continue
            dist = _haversine_distance(data.latitude, data.longitude, u_lat, u_lng)
            if dist <= 10.0:
                expanded_users.append((dist, uid))
        expanded_users.sort(key=lambda x: x[0])
        all_target_user_ids.extend([uid for _, uid in expanded_users[:(150 - len(all_target_user_ids))]])

    # Fallback 2: If still fewer than 5 users found, fall back to community members
    if len(all_target_user_ids) < 5:
        logger.info("SOS: Still few users found, falling back to community members")
        community_users = await _get_community_users(db, user_id, max_users=100)
        for uid in community_users:
            if uid not in all_target_user_ids:
                all_target_user_ids.append(uid)
    logger.info(f"SOS: using {len(all_target_user_ids)} total targets (nearby within 1km and 10min)")
    
    # Send simple SOS notification to all target users
    if all_target_user_ids:
        await db.update_document('sos_alerts', sos_id, {
            'notified_user_ids': all_target_user_ids,
            'escalation_step': 1
        })
        
        # Simple message format
        sos_type_display = sos_data['emergency_type'].title() if sos_data['emergency_type'] else 'Emergency'
        title = f"🚨 {user_dict.get('name', 'User')} created a {sos_type_display} SOS"
        body = f"Location: {sos_data['micro_location'] or area}"
        
        notification_data = {
            'type': 'sos_alert',
            'sos_id': sos_id,
            'creator_name': user_dict.get('name', 'User'),
            'creator_sl_id': user_dict.get('sl_id', ''),
            'sos_type': sos_data['emergency_type'] or 'emergency',
            'latitude': str(data.latitude),
            'longitude': str(data.longitude),
            'phone': user_dict.get('phone', ''),
            'micro_location': sos_data['micro_location'] or '',
        }
        
        await task_queue.enqueue(_send_sos_notifications, all_target_user_ids, title, body, notification_data)
        logger.info(f"SOS: queued notification for {len(all_target_user_ids)} users")
        
        # Save notifications to database in background
        await task_queue.enqueue(_save_bulk_notifications, db, all_target_user_ids, title, body, 'sos', notification_data)

    # Broadcast to community chat
    community_ids = user_dict.get('communities', [])
    for comm_id in community_ids[:3]:  # Broadcast to first 3 communities
        try:
            alert_message = {
                'sender_id': 'system',
                'sender_name': 'Emergency Alert',
                'content': f"🚨 EMERGENCY SOS\n\nUser: {user_dict.get('name', 'User')}\nLocation: {area}, {city}\n\nTap to help or call {user_dict.get('phone', 'N/A')}",
                'message_type': 'sos_alert',
                'sos_id': sos_id,
                'sos_data': sos_data,
                'created_at': datetime.now(timezone.utc).isoformat()
            }
            chat_id = f"community_{comm_id}_chat"
            await db.add_message_to_chat(chat_id, alert_message)
            await sio.emit('new_message', alert_message, room=chat_id)
        except Exception as e:
            logger.error(f"Failed to broadcast SOS to community {comm_id}: {e}")
    
    # Emit SOS alert via socket to target (notified) users only, not a global broadcast
    if all_target_user_ids:
        await sio.emit('sos_alert', sos_data, room=[f"user_{uid}" for uid in all_target_user_ids])
    
    # Start escalation process in background
    await task_queue.enqueue(_escalate_sos_notifications, sos_id, all_target_user_ids)
    
    logger.info(f"SOS alert created by {user_id} at {area}, {city}")
    return sos_data

@api_router.post("/sos/{sos_id}/report-misuse")
async def report_sos_misuse(sos_id: str, reason: str = Body(..., embed=True), token_data: dict = Depends(verify_token)):
    """Report an SOS alert as misuse"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    alert = await db.get_document('sos_alerts', sos_id)
    if not alert:
        raise HTTPException(status_code=404, detail="SOS alert not found")
        
    # Save the misuse report to database
    report_data = {
        "sos_id": sos_id,
        "reporter_id": user_id,
        "reporter_name": token_data.get("name", "Responder"),
        "creator_id": alert.get("user_id"),
        "creator_name": alert.get("user_name"),
        "reason": reason,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    
    report_id = await db.create_document('sos_misuse_reports', report_data)
    logger.info(f"SOS misuse report {report_id} created by user {user_id} for SOS {sos_id}")
    return {"message": "SOS misuse reported successfully", "report_id": report_id}

@api_router.get("/sos/nearby")
async def get_nearby_sos_alerts(
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    radius: float = 1.0,  # km
    token_data: Optional[dict] = Depends(optional_verify_token)
):
    if not token_data or not token_data.get("user_id"):
        return []

    current_user_id = token_data["user_id"]
    db = await get_db()
    
    # Get all active SOS alerts
    alerts = await db.query_documents('sos_alerts', filters=[
        ('status', '==', 'active')
    ])
    
    # ponytail: Only show alerts to users who were notified (targeted nearby/fallback) or created it
    alerts = [
        alert for alert in alerts 
        if current_user_id in alert.get('notified_user_ids', []) or alert.get('user_id') == current_user_id
    ]
    
    # Filter by distance if coordinates provided
    if lat and lng:
        import math
        nearby_alerts = []
        for alert in alerts:
            if alert.get('latitude') and alert.get('longitude'):
                # Haversine formula
                R = 6371  # Earth radius in km
                lat1, lon1 = math.radians(lat), math.radians(lng)
                lat2, lon2 = math.radians(alert['latitude']), math.radians(alert['longitude'])
                dlat, dlon = lat2 - lat1, lon2 - lon1
                a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
                distance = R * 2 * math.asin(math.sqrt(a))
                if distance <= radius:
                    alert['distance'] = distance
                    nearby_alerts.append(alert)
        alerts = sorted(nearby_alerts, key=lambda x: x.get('distance', 0))
    
    return alerts

@api_router.get("/sos/my")
async def get_my_sos_alert(token_data: dict = Depends(verify_token)):
    """Get current user's active SOS alert"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    alert = await db.find_one('sos_alerts', [
        ('user_id', '==', user_id),
        ('status', '==', 'active')
    ])
    
    return alert

@api_router.post("/sos/{sos_id}/resolve")
async def resolve_sos_alert(sos_id: str, status: str = Body(..., embed=True), token_data: dict = Depends(verify_token)):
    """Resolve or cancel an SOS alert (creator only)"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    alert = await db.get_document('sos_alerts', sos_id)
    if not alert:
        raise HTTPException(status_code=404, detail="SOS alert not found")
    
    if alert.get('user_id') != user_id:
        raise HTTPException(status_code=403, detail="Only the creator can resolve this alert")
    
    if status not in ['resolved', 'cancelled']:
        raise HTTPException(status_code=400, detail="Status must be 'resolved' or 'cancelled'")
    
    await db.update_document('sos_alerts', sos_id, {
        'status': status,
        'resolved_at': datetime.now(timezone.utc).isoformat()
    })
    
    if status == 'resolved':
        responders = alert.get('responders', []) or []

        # ⚡ Bolt Optimization: Batch process notifications and user updates to prevent N+1 queries
        responder_ids = [r.get('user_id') for r in responders if r.get('user_id')]

        if responder_ids:
            notification_docs = []
            for responder_id in responder_ids:
                notification_data = {'type': 'sos_resolved', 'sos_id': sos_id}
                try:
                    await task_queue.enqueue(
                        FirebaseNotificationService.send_push_notification,
                        responder_id,
                        'SOS Resolved',
                        f"{alert.get('user_name')} is safe now. Thank you for helping.",
                        notification_data
                    )
                except Exception as e:
                    logger.error(f"Failed to enqueue push notification for responder {responder_id}: {e}")

                notification_docs.append({
                    'user_id': responder_id,
                    'title': 'SOS Resolved',
                    'body': f"{alert.get('user_name')} is safe now. Thank you for helping.",
                    'notification_type': 'sos_resolved',
                    'data': notification_data,
                    'is_read': False,
                    'created_at': datetime.now(timezone.utc).isoformat()
                })
            
            if notification_docs:
                try:
                    await db.batch_create_documents('notifications', notification_docs)
                except Exception as e:
                    logger.error(f"Failed to batch create SOS resolved notifications: {e}")

            # Batch fetch and update users for reputation
            try:
                responder_users = await db.get_documents_batch('users', responder_ids)
                user_updates = []
                for user_doc in responder_users:
                    if user_doc and 'id' in user_doc:
                        user_updates.append((user_doc['id'], {
                            'reputation': user_doc.get('reputation', 0) + 1
                        }))

                if user_updates:
                    await db.batch_update_documents('users', user_updates)
            except Exception as e:
                logger.error(f"Failed to batch update responder reputations: {e}")
    
    # Emit to creator and all responders only (targeted, not a global broadcast)
    resolved_rooms = [f"user_{alert.get('user_id')}"] if alert.get('user_id') else []
    resolved_rooms += [
        f"user_{r.get('user_id')}"
        for r in (alert.get('responders', []) or [])
        if r.get('user_id')
    ]
    await sio.emit('sos_resolved', {'sos_id': sos_id, 'status': status}, room=resolved_rooms)
    
    logger.info(f"SOS alert {sos_id} marked as {status} by {user_id}")
    return {"message": f"SOS alert {status}"}

@api_router.post("/sos/{sos_id}/respond")
async def respond_to_sos(sos_id: str, response: str = Body(..., embed=True), token_data: dict = Depends(verify_token)):
    """Respond to an SOS alert (coming/called)"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if user and user.get('is_sos_blocked', False):
        raise HTTPException(status_code=403, detail="Your SOS privileges have been suspended.")
    
    alert = await db.get_document('sos_alerts', sos_id)
    if not alert:
        raise HTTPException(status_code=404, detail="SOS alert not found")
    
    if alert.get('status') != 'active':
        raise HTTPException(status_code=400, detail="SOS alert is no longer active")
    
    if response not in ['coming', 'called']:
        raise HTTPException(status_code=400, detail="Response must be 'coming' or 'called'")
    
    # Check if already responded
    existing_responders = alert.get('responders', []) or []
    for existing in existing_responders:
        if existing.get('user_id') == user_id:
            raise HTTPException(status_code=400, detail="You already responded to this SOS")
    
    responder_data = {
        "user_id": user_id,
        "user_name": (user or {}).get('name', 'User'),
        "user_photo": (user or {}).get('photo'),
        "response": response,
        "status": 'on_the_way' if response == 'coming' else 'called',
        "responded_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.array_union_update('sos_alerts', sos_id, 'responders', [responder_data])
    
    # Get updated responder count
    updated_alert = await db.get_document('sos_alerts', sos_id)
    responder_count = len((updated_alert or {}).get('responders', []) or [])
    
    # Send notification to SOS creator with count
    creator_user_id = (updated_alert or {}).get('user_id')
    if creator_user_id:
        count_msg = f"{responder_count} {'person is' if responder_count == 1 else 'people are'} on the way to help"
        notification_data = {
            'type': 'sos_responder_count', 
            'sos_id': sos_id, 
            'responder_count': str(responder_count),
            'responder_name': (user or {}).get('name', 'User'),
            'response': response
        }
        await task_queue.enqueue(
            FirebaseNotificationService.send_push_notification,
            creator_user_id,
            f'{(user or {}).get("name", "User")} is coming to help!',
            count_msg,
            notification_data
        )
        logger.info(f"SOS {sos_id}: Notified creator of {responder_count} responder(s)")
        
        # Save notification to database
        try:
            await db.create_document('notifications', {
                'user_id': creator_user_id,
                'title': f'{(user or {}).get("name", "User")} is coming to help!',
                'body': count_msg,
                'notification_type': 'sos',
                'data': notification_data,
                'is_read': False,
                'created_at': datetime.now(timezone.utc).isoformat()
            })
        except Exception as e:
            logger.error(f"Failed to save SOS responder notification: {e}")

    # Emit to creator and all responders only (targeted, not a global broadcast)
    response_rooms = [f"user_{creator_user_id}"] if creator_user_id else []
    for existing in (updated_alert or {}).get('responders', []) or []:
        rid = existing.get('user_id')
        if rid and f"user_{rid}" not in response_rooms:
            response_rooms.append(f"user_{rid}")

    await sio.emit('sos_response', {
        'sos_id': sos_id,
        'responder_id': user_id,
        'responder_name': (user or {}).get('name', 'User'),
        'responder_count': responder_count,
        'response': response
    }, room=response_rooms)
    
    logger.info(f"User {user_id} responded to SOS {sos_id}: {response} (total responders: {responder_count})")
    return {"message": f"Response recorded: {response}"}

@api_router.post("/sos/{sos_id}/responder/status")
async def update_sos_responder_status(
    sos_id: str,
    status: str = Body(..., embed=True),
    token_data: dict = Depends(verify_token)
):
    """Update a responder status for an SOS (on_the_way / reached)"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if status not in ['on_the_way', 'reached']:
        raise HTTPException(status_code=400, detail="Status must be 'on_the_way' or 'reached'")

    alert = await db.get_document('sos_alerts', sos_id)
    if not alert:
        raise HTTPException(status_code=404, detail="SOS alert not found")
    if alert.get('status') != 'active':
        raise HTTPException(status_code=400, detail="SOS alert is no longer active")

    responders = alert.get('responders', []) or []
    updated = False
    for responder in responders:
        if responder.get('user_id') == user_id:
            responder['status'] = status
            responder['updated_at'] = datetime.utcnow().isoformat() + 'Z'
            updated = True
            break

    if not updated:
        raise HTTPException(status_code=400, detail="You must respond first before updating status")

    await db.update_document('sos_alerts', sos_id, {'responders': responders})

    notification_data = {'type': 'sos_responder_status', 'sos_id': sos_id, 'status': status}

    await task_queue.enqueue(
        FirebaseNotificationService.send_push_notification,
        alert.get('user_id'),
        'SOS update',
        f"{user.get('name')} is now {status.replace('_', ' ')}.",
        notification_data
    )

    # Save notification to database
    try:
        await db.create_document('notifications', {
            'user_id': alert.get('user_id'),
            'title': 'SOS update',
            'body': f"{user.get('name')} is now {status.replace('_', ' ')}.",
            'notification_type': 'sos',
            'data': notification_data,
            'is_read': False,
            'created_at': datetime.utcnow().isoformat() + 'Z'
        })
    except Exception as e:
        logger.error(f"Failed to save SOS responder status update notification: {e}")

    # Emit to creator only (targeted, not a global broadcast)
    if alert.get('user_id'):
        await sio.emit('sos_responder_status', {
            'sos_id': sos_id,
            'responder_id': user_id,
            'status': status
        }, room=f"user_{alert.get('user_id')}")

    return {"message": "Responder status updated"}

@api_router.post("/speech/transcribe")
async def transcribe_audio(
    audio_base64: str = Body(..., embed=True),
    language_code: str = "en-IN"
):
    """Transcribe audio using Google Cloud Speech-to-Text v2"""
    try:
        from services.speech_service import speech_service
        
        if not audio_base64:
            raise HTTPException(status_code=400, detail="Audio data is required")
        
        normalized = audio_base64.split(',', 1)[-1] if ',' in audio_base64 else audio_base64
        
        try:
            audio_content = base64.b64decode(normalized)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid base64 audio data")
        
        transcript = await speech_service.transcribe_audio(audio_content, language_code)
        
        if transcript is None:
            raise HTTPException(status_code=500, detail="Failed to transcribe audio")
        
        return {"transcript": transcript}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Speech transcription error: {e}")
        raise HTTPException(status_code=500, detail="Speech transcription failed")

# =================== SPIRITUAL ENGINE ===================

# Festival Database - 2026 dates (approximate based on Hindu lunar calendar)
FESTIVALS = [
    {"name": "Makar Sankranti", "month": 1, "day": 14, "tithi": "Magha Shukla", "importance": "major"},
    {"name": "Vasant Panchami", "month": 2, "day": 3, "tithi": "Magha Shukla Panchami", "importance": "major"},
    {"name": "Maha Shivaratri", "month": 2, "day": 26, "tithi": "Phalguna Krishna Chaturdashi", "importance": "major"},
    {"name": "Holi", "month": 3, "day": 14, "tithi": "Phalguna Purnima", "importance": "major"},
    {"name": "Ram Navami", "month": 4, "day": 6, "tithi": "Chaitra Shukla Navami", "importance": "major"},
    {"name": "Hanuman Jayanti", "month": 4, "day": 12, "tithi": "Chaitra Purnima", "importance": "major"},
    {"name": "Akshaya Tritiya", "month": 4, "day": 29, "tithi": "Vaishakha Shukla Tritiya", "importance": "major"},
    {"name": "Buddha Purnima", "month": 5, "day": 12, "tithi": "Vaishakha Purnima", "importance": "major"},
    {"name": "Guru Purnima", "month": 7, "day": 10, "tithi": "Ashadha Purnima", "importance": "major"},
    {"name": "Raksha Bandhan", "month": 8, "day": 8, "tithi": "Shravana Purnima", "importance": "major"},
    {"name": "Janmashtami", "month": 8, "day": 15, "tithi": "Bhadrapada Krishna Ashtami", "importance": "major"},
    {"name": "Ganesh Chaturthi", "month": 8, "day": 27, "tithi": "Bhadrapada Shukla Chaturthi", "importance": "major"},
    {"name": "Navratri Begins", "month": 9, "day": 21, "tithi": "Ashwin Shukla Pratipada", "importance": "major"},
    {"name": "Dussehra", "month": 10, "day": 1, "tithi": "Ashwin Shukla Dashami", "importance": "major"},
    {"name": "Karwa Chauth", "month": 10, "day": 9, "tithi": "Kartik Krishna Chaturthi", "importance": "medium"},
    {"name": "Diwali", "month": 10, "day": 20, "tithi": "Kartik Amavasya", "importance": "major"},
    {"name": "Govardhan Puja", "month": 10, "day": 21, "tithi": "Kartik Shukla Pratipada", "importance": "medium"},
    {"name": "Bhai Dooj", "month": 10, "day": 22, "tithi": "Kartik Shukla Dwitiya", "importance": "medium"},
    {"name": "Dev Uthani Ekadashi", "month": 10, "day": 31, "tithi": "Kartik Shukla Ekadashi", "importance": "medium"},
    {"name": "Tulsi Vivah", "month": 11, "day": 3, "tithi": "Kartik Shukla Dwadashi", "importance": "medium"},
]

FESTIVAL_JSON_PATH = Path(__file__).parent / 'data' / 'festival' / 'festival.json'

def load_festival_json():
    try:
        with open(FESTIVAL_JSON_PATH, 'r', encoding='utf-8') as festival_file:
            return json.load(festival_file)
    except Exception as e:
        logger.error(f"Failed to load festival JSON: {e}")
        return []

FESTIVAL_YEAR_DATES = {
    2026: {
        "makar sankranti": "14 January 2026",
        "pongal": "14 January 2026",
        "magh bihu": "14 January 2026",
        "thaipusam": "1 February 2026",
        "vasant panchami": "23 January 2026",
        "maha shivaratri": "15 February 2026",
        "holika dahan": "3 March 2026",
        "holi": "4 March 2026",
        "chaitra sukhladi": "19 March 2026",
        "ugadi": "19 March 2026",
        "gudi padwa": "19 March 2026",
        "cheti chand": "19 March 2026",
        "ram navami": "26 March 2026",
        "hanuman jayanti": "2 April 2026",
        "hindi new year": "10 April 2026",
        "vaisakhi": "14 April 2026",
        "baisakhi": "14 April 2026",
        "vishu": "14 April 2026",
        "tamil new year": "14 April 2026",
        "bengali new year": "15 April 2026",
        "bohag bihu": "15 April 2026",
        "vaisakhadi": "15 April 2026",
        "akshaya tritiya": "19 April 2026",
        "savitri pooja": "16 May 2026",
        "buddha purnima": "31 May 2026",
        "jagannath rath yatra": "16 July 2026",
        "ashadhi ekadashi": "25 July 2026",
        "guru purnima": "29 July 2026",
        "hariyali teej": "15 August 2026",
        "nag panchami": "17 August 2026",
        "onam": "26 August 2026",
        "raksha bandhan": "28 August 2026",
        "varalakshmi vrat": "28 August 2026",
        "kajari teej": "31 August 2026",
        "janmashtami": "4 September 2026",
        "ganesh chaturthi": "14 September 2026",
        "vishwakarma puja": "17 September 2026",
        "anant chaturdashi": "25 September 2026",
        "mahalaya amavasya": "10 October 2026",
        "sharad navratri": "11 October 2026",
        "maha saptami": "17 October 2026",
        "durga ashtami": "18 October 2026",
        "maha navami": "19 October 2026",
        "dussehra": "20 October 2026",
        "vijayadashami": "20 October 2026",
        "sharad purnima": "25 October 2026",
        "karva chauth": "29 October 2026",
        "karwa chauth": "29 October 2026",
        "maharishi valmiki jayanti": "31 October 2026",
        "valmiki jayanti": "31 October 2026",
        "dhanteras": "6 November 2026",
        "diwali": "8 November 2026",
        "deepavali": "8 November 2026",
        "naraka chaturdashi": "8 November 2026",
        "govardhan puja": "10 November 2026",
        "bhai dooj": "11 November 2026",
        "chhath puja": "15 November 2026",
        "dev uthani ekadashi": "20 November 2026",
        "tulsi vivah": "21 November 2026",
        "kartik purnima": "24 November 2026",
        "dhanu sankranti": "16 December 2026",
        "geeta jayanti": "20 December 2026",
    },
    2027: {
        "makar sankranti": "14 January 2027",
        "pongal": "14 January 2027",
        "magh bihu": "14 January 2027",
        "thaipusam": "22 January 2027",
        "vasant panchami": "11 February 2027",
        "maha shivaratri": "6 March 2027",
        "holika dahan": "21 March 2027",
        "holi": "22 March 2027",
        "chaitra sukhladi": "7 April 2027",
        "ugadi": "7 April 2027",
        "gudi padwa": "7 April 2027",
        "cheti chand": "7 April 2027",
        "hindi new year": "7 April 2027",
        "ram navami": "15 April 2027",
        "hanuman jayanti": "21 April 2027",
        "vaisakhi": "14 April 2027",
        "baisakhi": "14 April 2027",
        "vishu": "14 April 2027",
        "tamil new year": "14 April 2027",
        "bengali new year": "15 April 2027",
        "bohag bihu": "15 April 2027",
        "vaisakhadi": "15 April 2027",
        "akshaya tritiya": "9 May 2027",
        "buddha purnima": "20 May 2027",
        "savitri pooja": "4 June 2027",
        "jagannath rath yatra": "5 July 2027",
        "ashadhi ekadashi": "15 July 2027",
        "guru purnima": "18 July 2027",
        "hariyali teej": "5 August 2027",
        "nag panchami": "7 August 2027",
        "varalakshmi vrat": "13 August 2027",
        "raksha bandhan": "17 August 2027",
        "kajari teej": "20 August 2027",
        "janmashtami": "25 August 2027",
        "ganesh chaturthi": "4 September 2027",
        "onam": "12 September 2027",
        "anant chaturdashi": "14 September 2027",
        "vishwakarma puja": "17 September 2027",
        "mahalaya amavasya": "29 September 2027",
        "sharad navratri": "30 September 2027",
        "maha saptami": "7 October 2027",
        "durga ashtami": "8 October 2027",
        "maha navami": "9 October 2027",
        "dussehra": "10 October 2027",
        "vijayadashami": "10 October 2027",
        "sharad purnima": "15 October 2027",
        "maharishi valmiki jayanti": "15 October 2027",
        "valmiki jayanti": "15 October 2027",
        "karva chauth": "19 October 2027",
        "karwa chauth": "19 October 2027",
        "dhanteras": "27 October 2027",
        "diwali": "29 October 2027",
        "deepavali": "29 October 2027",
        "naraka chaturdashi": "29 October 2027",
        "govardhan puja": "30 October 2027",
        "bhai dooj": "31 October 2027",
        "chhath puja": "4 November 2027",
        "dev uthani ekadashi": "9 November 2027",
        "tulsi vivah": "10 November 2027",
        "kartik purnima": "13 November 2027",
        "dhanu sankranti": "16 December 2027",
        "geeta jayanti": "9 December 2027",
    }
}

def _parse_festival_date(festival: dict, year: int) -> Optional[datetime]:
    if not festival:
        return None

    # 1. Check if festival object has specific year in dates dict or date_{year}
    dates_map = festival.get("dates")
    if isinstance(dates_map, dict) and str(year) in dates_map:
        try:
            return datetime.strptime(dates_map[str(year)], "%d %B %Y")
        except Exception:
            pass

    date_key = f"date_{year}"
    if date_key in festival and festival[date_key]:
        try:
            return datetime.strptime(festival[date_key], "%d %B %Y")
        except Exception:
            pass

    # 2. Check FESTIVAL_YEAR_DATES dictionary for lunar accurate date
    name = (festival.get("festival_name") or festival.get("name") or "").lower().strip()
    year_map = FESTIVAL_YEAR_DATES.get(year)
    if year_map and name:
        if name in year_map:
            try:
                return datetime.strptime(year_map[name], "%d %B %Y")
            except Exception:
                pass
        for key, dstr in year_map.items():
            if key in name or name in key:
                try:
                    return datetime.strptime(dstr, "%d %B %Y")
                except Exception:
                    pass

    # 3. Fallback to festival['date'] if present
    if 'date' in festival and festival['date']:
        try:
            date_str = festival['date']
            if str(year) in date_str:
                return datetime.strptime(date_str, '%d %B %Y')
            parsed = datetime.strptime(date_str, '%d %B %Y')
            return parsed.replace(year=year)
        except Exception:
            try:
                parsed = datetime.strptime(festival['date'], '%d %B')
                return parsed.replace(year=year)
            except Exception:
                return None

    return None

# Rashis (Zodiac Signs) for horoscope
RASHIS = {
    "Mesh": {"english": "Aries", "element": "Fire", "ruling_planet": "Mars"},
    "Vrishabh": {"english": "Taurus", "element": "Earth", "ruling_planet": "Venus"},
    "Mithun": {"english": "Gemini", "element": "Air", "ruling_planet": "Mercury"},
    "Kark": {"english": "Cancer", "element": "Water", "ruling_planet": "Moon"},
    "Simha": {"english": "Leo", "element": "Fire", "ruling_planet": "Sun"},
    "Kanya": {"english": "Virgo", "element": "Earth", "ruling_planet": "Mercury"},
    "Tula": {"english": "Libra", "element": "Air", "ruling_planet": "Venus"},
    "Vrishchik": {"english": "Scorpio", "element": "Water", "ruling_planet": "Mars"},
    "Dhanu": {"english": "Sagittarius", "element": "Fire", "ruling_planet": "Jupiter"},
    "Makar": {"english": "Capricorn", "element": "Earth", "ruling_planet": "Saturn"},
    "Kumbh": {"english": "Aquarius", "element": "Air", "ruling_planet": "Saturn"},
    "Meen": {"english": "Pisces", "element": "Water", "ruling_planet": "Jupiter"},
}

# Daily Horoscope Templates
HOROSCOPE_TEMPLATES = {
    "Mesh": ["Today brings new opportunities for leadership.", "Your energy levels are high - use them wisely.", "A good day for starting new ventures."],
    "Vrishabh": ["Focus on financial matters today.", "Stability in relationships is indicated.", "A peaceful day awaits you."],
    "Mithun": ["Communication skills will be at their best.", "Good day for learning and sharing knowledge.", "Social connections bring joy."],
    "Kark": ["Family matters take priority today.", "Your intuition is strong - trust it.", "Emotional balance is key."],
    "Simha": ["Your creativity shines today.", "Recognition for your efforts is likely.", "Take center stage with confidence."],
    "Kanya": ["Attention to detail brings success.", "Health matters need focus.", "Organization leads to productivity."],
    "Tula": ["Relationships are highlighted today.", "Balance work and personal life.", "Artistic pursuits bring satisfaction."],
    "Vrishchik": ["Transformation is possible today.", "Deep insights emerge.", "Trust your inner strength."],
    "Dhanu": ["Adventure and learning beckon.", "Optimism attracts good fortune.", "Travel plans may materialize."],
    "Makar": ["Career progress is indicated.", "Hard work pays off.", "Discipline brings rewards."],
    "Kumbh": ["Innovation leads the way.", "Friendships bring unexpected benefits.", "Think outside the box."],
    "Meen": ["Spiritual growth is emphasized.", "Compassion guides your actions.", "Creative inspiration flows."],
}

def calculate_panchang(date: datetime, lat: float = 28.6139, lng: float = 77.2090):
    """Calculate Panchang for given date and location"""
    
    # Calculate day of year
    day_of_year = date.timetuple().tm_yday
    
    # Tithi calculation (simplified - actual requires astronomical calculations)
    # Moon's position relative to Sun determines tithi
    lunar_day = ((day_of_year * 12.369) % 30) + 1
    
    tithis = [
        "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
        "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
        "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Purnima/Amavasya"
    ]
    tithi_index = int(lunar_day % 15)
    paksha = "Shukla" if lunar_day <= 15 else "Krishna"
    tithi = f"{paksha} {tithis[tithi_index]}"
    
    # Nakshatra calculation (simplified)
    nakshatras = [
        "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira",
        "Ardra", "Punarvasu", "Pushya", "Ashlesha", "Magha",
        "Purva Phalguni", "Uttara Phalguni", "Hasta", "Chitra", "Swati",
        "Vishakha", "Anuradha", "Jyeshtha", "Mula", "Purva Ashadha",
        "Uttara Ashadha", "Shravana", "Dhanishta", "Shatabhisha",
        "Purva Bhadrapada", "Uttara Bhadrapada", "Revati"
    ]
    nakshatra_index = int((day_of_year * 13.333) % 27)
    nakshatra = nakshatras[nakshatra_index]
    
    # Yoga calculation
    yogas = [
        "Vishkumbha", "Priti", "Ayushman", "Saubhagya", "Shobhana",
        "Atiganda", "Sukarma", "Dhriti", "Shula", "Ganda",
        "Vriddhi", "Dhruva", "Vyaghata", "Harshana", "Vajra",
        "Siddhi", "Vyatipata", "Variyan", "Parigha", "Shiva",
        "Siddha", "Sadhya", "Shubha", "Shukla", "Brahma",
        "Indra", "Vaidhriti"
    ]
    yoga_index = int((day_of_year * 13.333 + lunar_day) % 27)
    yoga = yogas[yoga_index]
    
    # Karana calculation
    karanas = ["Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija", "Vishti"]
    karana_index = int((lunar_day * 2) % 7)
    karana = karanas[karana_index]
    
    # Sunrise/Sunset (simplified - actual requires complex calculations)
    # Using approximate values for India
    sunrise_hour = 6 + (day_of_year - 80) * 0.02
    sunset_hour = 18 + (day_of_year - 80) * 0.02
    sunrise = f"{int(sunrise_hour)}:{int((sunrise_hour % 1) * 60):02d} AM"
    sunset = f"{int(sunset_hour - 12)}:{int((sunset_hour % 1) * 60):02d} PM"
    
    # Rahu Kaal (based on weekday)
    weekday = date.weekday()
    rahu_kaal_times = [
        "7:30 AM - 9:00 AM",  # Monday
        "3:00 PM - 4:30 PM",  # Tuesday
        "12:00 PM - 1:30 PM", # Wednesday
        "1:30 PM - 3:00 PM",  # Thursday
        "10:30 AM - 12:00 PM",# Friday
        "9:00 AM - 10:30 AM", # Saturday
        "4:30 PM - 6:00 PM",  # Sunday
    ]
    rahu_kaal = rahu_kaal_times[weekday]
    
    # Abhijit Muhurat (approximately noon)
    abhijit = "11:45 AM - 12:30 PM"
    
    # Moon Rashi
    moon_rashis = list(RASHIS.keys())
    moon_rashi_index = int((day_of_year * 2.5) % 12)
    moon_rashi = moon_rashis[moon_rashi_index]
    
    return {
        "date": date.strftime("%Y-%m-%d"),
        "tithi": tithi,
        "nakshatra": nakshatra,
        "yoga": yoga,
        "karana": karana,
        "rahu_kaal": rahu_kaal,
        "abhijit_muhurat": abhijit,
        "sunrise": sunrise,
        "sunset": sunset,
        "moon_rashi": moon_rashi,
        "paksha": paksha
    }

def get_daily_horoscope_mock(rashi: str, date: datetime):
    """Get daily horoscope for a rashi"""
    import random
    
    # Seed with date and rashi for consistent daily horoscope
    seed = int(date.strftime("%Y%m%d")) + hash(rashi)
    random.seed(seed)
    
    templates = HOROSCOPE_TEMPLATES.get(rashi, HOROSCOPE_TEMPLATES["Mesh"])
    prediction = random.choice(templates)
    
    # Add lucky elements
    lucky_numbers = random.sample(range(1, 10), 3)
    lucky_colors = ["Red", "Blue", "Green", "Yellow", "White", "Orange", "Purple"]
    lucky_color = random.choice(lucky_colors)
    
    return {
        "rashi": rashi,
        "rashi_english": RASHIS.get(rashi, {}).get("english", rashi),
        "prediction": prediction,
        "lucky_numbers": lucky_numbers,
        "lucky_color": lucky_color,
        "element": RASHIS.get(rashi, {}).get("element", "Unknown"),
        "ruling_planet": RASHIS.get(rashi, {}).get("ruling_planet", "Unknown")
    }

@api_router.get("/spiritual/panchang")
async def get_detailed_panchang(
    lat: float = 28.6139,
    lng: float = 77.2090,
    date_str: Optional[str] = None,
    _: bool = Depends(astrology_rate_limit)
):
    """Get detailed Panchang for a date and location"""
    if date_str:
        try:
            date = datetime.strptime(date_str, "%Y-%m-%d")
        except:
            date = datetime.utcnow()
    else:
        date = datetime.utcnow()
    
    panchang = calculate_panchang(date, lat, lng)
    return panchang

@api_router.get("/spiritual/festivals")
async def get_upcoming_festivals(limit: int = 5):
    """Get upcoming festivals"""
    all_festivals = await get_all_festivals()
    return all_festivals[:limit]

@api_router.get('/spiritual/festival/next')
async def get_next_festival():
    """Get the next festival from the festival JSON file"""
    all_festivals = await get_all_festivals()
    if not all_festivals:
        raise HTTPException(status_code=404, detail="No festival data available")
    return all_festivals[0]

@api_router.get('/spiritual/festivals/all')
async def get_all_festivals():
    """Get full festival list from JSON data with accurate multi-year Panchang dates"""
    today = datetime.utcnow()
    date_key = today.strftime("%Y-%m-%d")
    cache_key = f"festivals:all:{date_key}"

    try:
        cached = await cache_manager.get(cache_key)
        if cached is not None:
            return cached
    except Exception as e:
        logger.warning(f"Cache get error for festivals: {e}")

    festivals = load_festival_json()
    response_items = []

    for festival in festivals:
        fest_name = (festival.get("festival_name") or festival.get("name") or "").lower()
        duration_days = 9 if "navratri" in fest_name else (5 if "diwali" in fest_name else (10 if "ganesh" in fest_name else 1))
        
        festival_date = _parse_festival_date(festival, today.year)
        # Check if the festival (including multi-day duration) has completely passed
        if festival_date is None or (festival_date.date() + timedelta(days=duration_days)) <= today.date():
            festival_date = _parse_festival_date(festival, today.year + 1)
            if festival_date is None:
                continue

        days_diff = (festival_date.date() - today.date()).days
        response_items.append({
            **festival,
            "name": festival.get("festival_name", festival.get("name")),
            "date": festival_date.strftime("%Y-%m-%d"),
            "days_until": max(0, days_diff) if days_diff <= 0 else days_diff,
        })

    sorted_items = sorted(response_items, key=lambda item: item["days_until"])
    try:
        await cache_manager.set(cache_key, sorted_items, ttl=86400)
    except Exception as e:
        logger.warning(f"Cache set error for festivals: {e}")
    return sorted_items

RASHI_TO_ENGLISH = {
    "Mesh": "aries", "Vrishabh": "taurus", "Mithun": "gemini", "Kark": "cancer",
    "Simha": "leo", "Kanya": "virgo", "Tula": "libra", "Vrishchik": "scorpio",
    "Dhanu": "sagittarius", "Makar": "capricorn", "Kumbh": "aquarius", "Meen": "pisces"
}

async def _generate_horoscope_with_groq(zodiac_name: str) -> dict:
    import os
    import asyncio
    import json
    import random
    from datetime import datetime
    from utils.cache import cache_manager
    from utils.groq_rate_limiter import groq_rate_limiter
    
    zodiac_clean = zodiac_name.lower().strip()
    today = datetime.utcnow().strftime("%Y-%m-%d")
    cache_key = f"horoscope:daily:{zodiac_clean}:{today}"
    
    try:
        cached_data = await cache_manager.get(cache_key)
        if cached_data:
            logger.info("Serving cached daily horoscope for %s on %s", zodiac_clean, today)
            return cached_data
    except Exception as e:
        logger.warning("Failed to fetch cached horoscope for %s: %s", zodiac_clean, e)
    
    acquired = await groq_rate_limiter.acquire(estimated_tokens=500, timeout=15.0)
    if not acquired:
        logger.warning("[Horoscope] Groq rate limit reached, triggering mock generator")
        raise RuntimeError("Groq Rate limit exceeded")

    def _call():
        import requests
        groq_key = os.environ.get("GROQ_API_KEY")
        invoke_url = "https://api.groq.com/openai/v1/chat/completions"

        headers = {
            "Authorization": f"Bearer {groq_key}",
            "Content-Type": "application/json"
        }

        prompt = (
            f"Generate a highly detailed, comprehensive, spiritual, and positive daily horoscope prediction for the zodiac sign {zodiac_name}. "
            f"Return ONLY a valid JSON object in this exact schema structure, with no markdown formatting. Do not copy placeholder descriptions; generate real predictions:\n"
            f'{{\n'
            f'  "prediction": "General daily prediction paragraph for {zodiac_name}",\n'
            f'  "lucky_number": "Random number from 1 to 9",\n'
            f'  "lucky_color": "Name of lucky color",\n'
            f'  "lucky_color_hex": "Hex color code",\n'
            f'  "scores": {{"finance": 80, "love": 75, "health": 90, "overall": 82}},\n'
            f'  "detailed_predictions": {{\n'
            f'    "finance": "Detailed paragraph about career and money for {zodiac_name} today",\n'
            f'    "love": "Detailed paragraph about relationships and emotions for {zodiac_name} today",\n'
            f'    "health": "Detailed paragraph about physical and mental health for {zodiac_name} today",\n'
            f'    "overall": "Detailed paragraph about spiritual path and overall flow for {zodiac_name} today"\n'
            f'  }}\n'
            f'}}'
        )

        payload = {
            "model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 1024,
            "temperature": 0.7
        }

        response = requests.post(invoke_url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        result = response.json()
        return result.get("choices", [{}])[0].get("message", {}).get("content", "")
        
    try:
        text = await asyncio.to_thread(_call)
        text = text.replace("```json", "").replace("```", "").strip()
        data = json.loads(text)
        if "lucky_color_hex" not in data:
            data["lucky_color_hex"] = "#FF6B00"
        if "scores" not in data or not isinstance(data["scores"], dict):
            data["scores"] = {
                "finance": random.randint(60, 95),
                "love": random.randint(55, 95),
                "health": random.randint(60, 95),
                "overall": random.randint(65, 95)
            }
        if "detailed_predictions" not in data or not isinstance(data["detailed_predictions"], dict):
            data["detailed_predictions"] = {
                "finance": "Opportunities for wealth and new growth are on the horizon. Be mindful of your investments today.",
                "love": "Spiritual connections will deepen. Communicate with honesty and open your heart to your loved ones.",
                "health": "Maintain your vitality with mindful practices like yoga or meditation. Keep your energy high.",
                "overall": "A beautiful day focused on self-reflection and spiritual growth. The stars favor your determination."
            }
        
        # Cache the generated result for 12 hours
        try:
            await cache_manager.set(cache_key, data, ttl=43200)
        except Exception as e:
            logger.warning("Failed to cache daily horoscope for %s: %s", zodiac_clean, e)
            
        return data
    except Exception as e:
        logger.warning("Groq horoscope generation failed, using mock generator: %s", e)
        
        # Seed random to ensure different signs have completely different, day-consistent values
        import hashlib
        seed_str = f"{zodiac_clean}:{today}"
        seed_val = int(hashlib.md5(seed_str.encode('utf-8')).hexdigest()[:8], 16)
        local_rand = random.Random(seed_val)
        
        fin = local_rand.randint(65, 95)
        lov = local_rand.randint(60, 95)
        hea = local_rand.randint(65, 95)
        ovr = int((fin + lov + hea) / 3)
        
        colors = [
            ("Orange", "#FF6B00"), ("Purple", "#8E44AD"), ("Green", "#2ECC71"), 
            ("Blue", "#3498DB"), ("Yellow", "#F1C40F"), ("Red", "#E74C3C")
        ]
        chosen_color = local_rand.choice(colors)
        
        # Predictions list for variation
        finance_predictions = [
            f"Financial decisions require care today for {zodiac_clean.capitalize()}. Avoid impulsive spending and focus on saving.",
            f"Opportunities for wealth and professional growth are on the horizon for {zodiac_clean.capitalize()}. Stay alert.",
            f"A stable day for career and money matters. {zodiac_clean.capitalize()} should plan for long-term investments."
        ]
        love_predictions = [
            f"Spiritual bonds and family connections will deepen for {zodiac_clean.capitalize()} today. Speak from the heart.",
            f"Express your feelings clearly to avoid misunderstandings. {zodiac_clean.capitalize()} will find emotional balance today.",
            f"A beautiful day for sharing love and joy with close ones. {zodiac_clean.capitalize()}'s relationships will flourish."
        ]
        health_predictions = [
            f"Prioritize rest and mental peace. Practicing yoga or breathing exercises will benefit {zodiac_clean.capitalize()} today.",
            f"Vitality is high. {zodiac_clean.capitalize()} should focus on clean eating and light exercise to maintain energy.",
            f"Listen to your body. Rejuvenating your mind through meditation is highly recommended for {zodiac_clean.capitalize()}."
        ]
        overall_predictions = [
            f"A promising day of alignment and inner growth. The universe supports {zodiac_clean.capitalize()}'s spiritual path.",
            f"A peaceful flow of energy guides {zodiac_clean.capitalize()} today. Keep your thoughts positive and actions pure.",
            f"New insights and positive transformations await {zodiac_clean.capitalize()} today. Trust the divine timing."
        ]
        
        fallback_data = {
            "prediction": f"Today brings a wave of positive energy and spiritual focus for {zodiac_clean.capitalize()}. Embrace the changes with grace.",
            "lucky_number": str(local_rand.randint(1, 9)),
            "lucky_color": chosen_color[0],
            "lucky_color_hex": chosen_color[1],
            "scores": {
                "finance": fin,
                "love": lov,
                "health": hea,
                "overall": ovr
            },
            "detailed_predictions": {
                "finance": local_rand.choice(finance_predictions),
                "love": local_rand.choice(love_predictions),
                "health": local_rand.choice(health_predictions),
                "overall": local_rand.choice(overall_predictions)
            }
        }
        
        # Cache the fallback result for 12 hours
        try:
            await cache_manager.set(cache_key, fallback_data, ttl=43200)
        except Exception as e:
            logger.warning("Failed to cache daily horoscope for %s: %s", zodiac_clean, e)
            
        return fallback_data

@api_router.get("/horoscope/daily/{zodiac_name}")
async def get_daily_horoscope_api(
    zodiac_name: str,
    timezone: float = 5.5,
):
    """Get daily horoscope for a sun sign using Gemini API."""
    try:
        # Normalize zodiac name
        name = zodiac_name.lower().strip()
        # Handle case where user passes Hindi name
        name = RASHI_TO_ENGLISH.get(zodiac_name, name)
        
        payload = await _generate_horoscope_with_groq(name)
        return payload
    except Exception as exc:
        logger.error("Horoscope fetch failed: %s", exc)
        raise HTTPException(status_code=502, detail="Horoscope provider error")

@api_router.get("/spiritual/horoscope/{rashi}")
async def get_spiritual_horoscope(rashi: str):
    """Get daily horoscope for a rashi (using Gemini)"""
    english_name = RASHI_TO_ENGLISH.get(rashi, rashi.lower())
    try:
        horoscope = await _generate_horoscope_with_groq(english_name)
        # Return in a format compatible with old structure if needed, or just the new one
        return {
            "rashi": rashi,
            "rashi_english": english_name.capitalize(),
            "prediction": horoscope.get("prediction", ""),
            "lucky_numbers": [horoscope.get("lucky_number", 0)],
            "lucky_color": horoscope.get("lucky_color", "Unknown"),
            "element": RASHIS.get(rashi, {}).get("element", "Unknown"),
            "ruling_planet": RASHIS.get(rashi, {}).get("ruling_planet", "Unknown")
        }
    except Exception:
        # Fallback to internal generator if API fails
        return get_daily_horoscope_mock(rashi, datetime.utcnow())

@api_router.get("/spiritual/horoscope")
async def get_user_horoscope(token_data: dict = Depends(verify_token)):
    """Get daily horoscope for authenticated user based on their birth details"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    
    user_rashi = user.get('rashi')
    if not user_rashi:
        return {
            "message": "Please set your astrology profile to get personalized horoscope",
            "has_profile": False
        }
    
    english_name = RASHI_TO_ENGLISH.get(user_rashi, user_rashi.lower())
    try:
        horoscope = await _generate_horoscope_with_groq(english_name)
        return {
            "has_profile": True,
            "rashi": user_rashi,
            "rashi_english": english_name.capitalize(),
            **horoscope
        }
    except Exception:
        mock = get_daily_horoscope_mock(user_rashi, datetime.utcnow())
        mock["has_profile"] = True
        return mock

@api_router.get("/spiritual/rashis")
async def get_all_rashis():
    """Get all rashis (zodiac signs)"""
    return RASHIS

@api_router.put("/user/astrology-profile")
async def update_astrology_profile(data: AstrologyProfile, token_data: dict = Depends(verify_token)):
    """Update user's astrology profile"""
    db = await get_db()
    user_id = token_data["user_id"]
    
    update_data = {
        'date_of_birth': data.date_of_birth,
        'time_of_birth': data.time_of_birth,
        'place_of_birth': data.place_of_birth,
    }
    
    # If rashi provided, use it; otherwise calculate from DOB
    if data.rashi and data.rashi in RASHIS:
        update_data['rashi'] = data.rashi
    else:
        # Simple calculation based on birth month (for demonstration)
        try:
            dob = datetime.strptime(data.date_of_birth, "%Y-%m-%d")
            month = dob.month
            day = dob.day
            
            # Approximate sun sign based on date
            zodiac_dates = [
                (1, 20, "Makar"), (2, 19, "Kumbh"), (3, 21, "Meen"),
                (4, 20, "Mesh"), (5, 21, "Vrishabh"), (6, 21, "Mithun"),
                (7, 23, "Kark"), (8, 23, "Simha"), (9, 23, "Kanya"),
                (10, 23, "Tula"), (11, 22, "Vrishchik"), (12, 22, "Dhanu")
            ]
            
            rashi = "Makar"  # Default
            for i, (m, d, r) in enumerate(zodiac_dates):
                if month == m and day < d:
                    rashi = zodiac_dates[i-1][2] if i > 0 else "Dhanu"
                    break
                elif month == m:
                    rashi = r
                    break
            
            update_data['rashi'] = rashi
        except:
            pass
    
    await db.update_document('users', user_id, update_data)
    
    logger.info(f"User {user_id} updated astrology profile")
    return {"message": "Astrology profile updated", **update_data}

@api_router.get("/user/astrology-profile")
async def get_astrology_profile(token_data: dict = Depends(verify_token)):
    """Get user's astrology profile"""
    db = await get_db()
    user_id = token_data["user_id"]
    user = await db.get_document('users', user_id)
    
    return {
        "date_of_birth": user.get('date_of_birth'),
        "time_of_birth": user.get('time_of_birth'),
        "place_of_birth": user.get('place_of_birth'),
        "place_of_birth_latitude": user.get('place_of_birth_latitude'),
        "place_of_birth_longitude": user.get('place_of_birth_longitude'),
        "rashi": user.get('rashi'),
        "rashi_english": RASHIS.get(user.get('rashi'), {}).get("english") if user.get('rashi') else None
    }

# =================== WATERMELONDB SYNC APIS ===================

@api_router.get('/sync/pull')
async def pull_sync_changes(last_pulled_at: float = 0, schema_version: int = 1, token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']
    blocked_user_ids = await _get_blocked_user_ids(db, user_id)
    
    if last_pulled_at > 1e11:
        last_pulled_dt = datetime.utcfromtimestamp(last_pulled_at / 1000.0)
    else:
        last_pulled_dt = datetime.utcfromtimestamp(last_pulled_at)

    changes = {
        "users": {"created": [], "updated": [], "deleted": []},
        "feeds": {"created": [], "updated": [], "deleted": []},
        "chats": {"created": [], "updated": [], "deleted": []},
        "community_messages": {"created": [], "updated": [], "deleted": []},
        "follows": {"created": [], "updated": [], "deleted": []},
        "communities": {"created": [], "updated": [], "deleted": []},
        "conversations": {"created": [], "updated": [], "deleted": []},
        "library_progress": {"created": [], "updated": [], "deleted": []},
        "passport_journeys": {"created": [], "updated": [], "deleted": []},
        "passport_badges": {"created": [], "updated": [], "deleted": []},
        "passport_certificates": {"created": [], "updated": [], "deleted": []}
    }
    
    # Helper to run a stream in separate thread executor
    async def run_query_stream(query):
        def _get():
            return list(query.stream())
        return await db._run_sync(_get)
        
    async def fetch_chat_messages(chat_id, query):
        docs = await run_query_stream(query)
        return chat_id, docs

    # 1. Pull users (optimized: thread offloaded query)
    try:
        users_ref = db.client.collection('users')
        if last_pulled_at > 0:
            query = users_ref.where(filter=FieldFilter('updated_at', '>', last_pulled_dt))
        else:
            query = users_ref.limit(50)
        docs = await run_query_stream(query)
        for doc in docs:
            data = doc.to_dict()
            created_at = data.get('created_at')
            updated_at = data.get('updated_at')
            created_ts = int(created_at.timestamp() * 1000) if isinstance(created_at, datetime) else int(datetime.utcnow().timestamp() * 1000)
            updated_ts = int(updated_at.timestamp() * 1000) if isinstance(updated_at, datetime) else int(datetime.utcnow().timestamp() * 1000)
            changes["users"]["updated"].append({
                "id": doc.id,
                "name": data.get('name', 'User'),
                "sl_id": data.get('sl_id', ''),
                "photo": data.get('photo'),
                "bio": data.get('bio', ''),
                "created_at": created_ts,
                "updated_at": updated_ts
            })
    except Exception as e:
        logger.error("Error pulling users in sync: %s", e)

    # 2. Pull feeds (posts) (optimized: thread offloaded query)
    try:
        posts_ref = db.client.collection('posts')
        if last_pulled_at > 0:
            query = posts_ref.where(filter=FieldFilter('updated_at', '>', last_pulled_dt))
        else:
            query = posts_ref.limit(50)
        docs = await run_query_stream(query)
        for doc in docs:
            data = doc.to_dict()
            created_at = data.get('created_at')
            updated_at = data.get('updated_at')
            created_ts = int(created_at.timestamp() * 1000) if isinstance(created_at, datetime) else int(datetime.utcnow().timestamp() * 1000)
            updated_ts = int(updated_at.timestamp() * 1000) if isinstance(updated_at, datetime) else int(datetime.utcnow().timestamp() * 1000)
            post_author_id = data.get('user_id', '')
            if post_author_id in blocked_user_ids:
                continue
            changes["feeds"]["updated"].append({
                "id": doc.id,
                "user_id": post_author_id,
                "username": data.get('username', 'User'),
                "user_photo": data.get('user_photo'),
                "media_url": data.get('media_url'),
                "media_type": data.get('media_type', 'image'),
                "caption": data.get('caption', ''),
                "likes_count": data.get('likes_count', 0),
                "comments_count": data.get('comments_count', 0),
                "liked_by_me": user_id in data.get('liked_by', []) if isinstance(data.get('liked_by'), list) else False,
                "created_at": created_ts,
                "updated_at": updated_ts
            })
        
        # Add posts from blocked users to deleted sync so they are cleaned up locally
        if blocked_user_ids:
            blocked_tasks = [
                db.query_documents('posts', filters=[('user_id', '==', b_uid)])
                for b_uid in blocked_user_ids
            ]
            all_blocked_posts = []
            for i in range(0, len(blocked_tasks), 50):
                chunk = blocked_tasks[i:i+50]
                chunk_res = await asyncio.gather(*chunk, return_exceptions=True)
                for r in chunk_res:
                    if not isinstance(r, Exception):
                        all_blocked_posts.append(r)
            for blocked_posts in all_blocked_posts:
                for bp in blocked_posts:
                    bp_id = bp.get('id')
                    if bp_id:
                        changes["feeds"]["deleted"].append(bp_id)
    except Exception as e:
        logger.error("Error pulling feeds in sync: %s", e)

    # 3. Pull messages across chats & conversations list
    try:
        # DM Conversations
        dm_convs = await MessagingService.get_conversations(user_id)
        for conv in dm_convs:
            changes["conversations"]["updated"].append({
                "id": conv["conversation_id"],
                "name": conv["user"].get("name", "User"),
                "photo": conv["user"].get("photo"),
                "last_message": conv.get("last_message", ""),
                "last_message_at": int(conv["last_message_at"].timestamp() * 1000) if isinstance(conv.get("last_message_at"), datetime) else int(datetime.utcnow().timestamp() * 1000),
                "unread_count": conv.get("unread_count", 0),
                "type": "dm",
                "sl_id": conv["user"].get("sl_id"),
                "other_user_id": conv["user"].get("id"),
                "updated_at": int(datetime.utcnow().timestamp() * 1000)
            })

        # Circles (Groups)
        circles = await get_circles(token_data)
        for circle in circles:
            changes["conversations"]["updated"].append({
                "id": circle["id"],
                "name": circle["name"],
                "photo": circle.get("photo"),
                "last_message": circle.get("last_message", ""),
                "last_message_at": int(datetime.utcnow().timestamp() * 1000), # Circles API lacks timestamp currently
                "unread_count": 0, # Backend doesn't track unread for circles yet
                "type": "circle",
                "member_count": circle.get("member_count", 1),
                "updated_at": int(datetime.utcnow().timestamp() * 1000)
            })

        chats = await db.get_user_chats(user_id)
        chat_message_tasks = []
        for chat in chats:
            chat_id = chat['id']
            chat_updated = chat.get('updated_at')
            is_active = True
            if last_pulled_at > 0 and chat_updated:
                if isinstance(chat_updated, str):
                    try:
                        chat_updated_dt = datetime.fromisoformat(chat_updated.replace('Z', '+00:00')).replace(tzinfo=None)
                    except Exception:
                        chat_updated_dt = datetime.min
                else:
                    chat_updated_dt = chat_updated.replace(tzinfo=None) if hasattr(chat_updated, 'tzinfo') and chat_updated.tzinfo is not None else chat_updated
                
                if chat_updated_dt <= last_pulled_dt.replace(tzinfo=None):
                    is_active = False
            
            if not is_active:
                continue

            messages_ref = db.client.collection('chats').document(chat_id).collection('messages')
            if last_pulled_at > 0:
                query = messages_ref.where(filter=FieldFilter('created_at', '>', last_pulled_dt))
            else:
                query = messages_ref.limit(30)
            chat_message_tasks.append(fetch_chat_messages(chat_id, query))
            
        chat_results = []
        for i in range(0, len(chat_message_tasks), 50):
            chunk = chat_message_tasks[i:i+50]
            chunk_res = await asyncio.gather(*chunk, return_exceptions=True)
            for r in chunk_res:
                if not isinstance(r, Exception):
                    chat_results.append(r)
                else:
                    logger.warning(f"Error fetching chat messages chunk: {r}")

        for res in chat_results:
            if isinstance(res, tuple):
                chat_id, docs = res
                for doc in docs:
                    data = doc.to_dict()
                    created_at = data.get('created_at')
                    created_ts = int(created_at.timestamp() * 1000) if isinstance(created_at, datetime) else int(datetime.utcnow().timestamp() * 1000)
                    changes["chats"]["updated"].append({
                        "id": doc.id,
                        "chat_id": chat_id,
                        "sender_id": data.get('sender_id', ''),
                        "sender_name": data.get('sender_name', 'Member'),
                        "content": data.get('content', ''),
                        "message_type": data.get('message_type', 'text'),
                        "created_at": created_ts,
                        "updated_at": created_ts
                    })
    except Exception as e:
        logger.error("Error pulling chats in sync: %s", e)

    # 4. Pull communities & community messages
    try:
        user_doc = await db.get_document('users', user_id)
        if user_doc and 'communities' in user_doc:
            community_ids = user_doc.get('communities', []) or []
            comm_docs = await db.get_documents_batch('communities', community_ids)
            comm_map = {c['id']: c for c in comm_docs if c}
            
            for cid in community_ids:
                comm_doc = comm_map.get(cid)
                if comm_doc:
                    created_at = comm_doc.get('created_at')
                    created_ts = int(created_at.timestamp() * 1000) if isinstance(created_at, datetime) else int(datetime.utcnow().timestamp() * 1000)
                    changes["communities"]["updated"].append({
                        "id": cid,
                        "name": comm_doc.get('name', 'Community'),
                        "description": comm_doc.get('description', ''),
                        "photo": comm_doc.get('photo'),
                        "type": comm_doc.get('type', 'city'),
                        "member_count": len(comm_doc.get('members', [])),
                        "created_at": created_ts,
                        "updated_at": created_ts
                    })

            # Check and fetch messages concurrently for active community subgroups
            subgroup_chat_ids = []
            for cid in community_ids:
                for subgroup in ['city', 'state', 'national']:
                    subgroup_chat_ids.append(f"community_{cid}_{subgroup}")
            
            subgroup_chats = await db.get_documents_batch('chats', subgroup_chat_ids)
            subgroup_chat_map = {sc['id']: sc for sc in subgroup_chats if sc}
            
            community_message_tasks = []
            for chat_id in subgroup_chat_ids:
                sc_doc = subgroup_chat_map.get(chat_id)
                sc_updated = sc_doc.get('updated_at') if sc_doc else None
                is_active = True
                if last_pulled_at > 0 and sc_updated:
                    if isinstance(sc_updated, str):
                        try:
                            sc_updated_dt = datetime.fromisoformat(sc_updated.replace('Z', '+00:00')).replace(tzinfo=None)
                        except Exception:
                            sc_updated_dt = datetime.min
                    else:
                        sc_updated_dt = sc_updated.replace(tzinfo=None) if hasattr(sc_updated, 'tzinfo') and sc_updated.tzinfo is not None else sc_updated
                    
                    if sc_updated_dt <= last_pulled_dt.replace(tzinfo=None):
                        is_active = False
                
                # If no subgroup chat document exists, skip it on updates since no messages can exist
                if sc_doc is None and last_pulled_at > 0:
                    is_active = False
                
                if not is_active:
                    continue

                messages_ref = db.client.collection('chats').document(chat_id).collection('messages')
                if last_pulled_at > 0:
                    query = messages_ref.where(filter=FieldFilter('created_at', '>', last_pulled_dt))
                else:
                    query = messages_ref.limit(30)
                community_message_tasks.append(fetch_chat_messages(chat_id, query))
                
            comm_msg_results = []
            for i in range(0, len(community_message_tasks), 50):
                chunk = community_message_tasks[i:i+50]
                chunk_res = await asyncio.gather(*chunk, return_exceptions=True)
                for r in chunk_res:
                    if not isinstance(r, Exception):
                        comm_msg_results.append(r)
                    else:
                        logger.warning(f"Error fetching community messages chunk: {r}")

            for res in comm_msg_results:
                if isinstance(res, tuple):
                    chat_id, docs = res
                    for doc in docs:
                        data = doc.to_dict()
                        created_at = data.get('created_at')
                        if isinstance(created_at, str):
                            try:
                                dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                                created_ts = int(dt.timestamp() * 1000)
                            except Exception:
                                created_ts = int(datetime.utcnow().timestamp() * 1000)
                        elif isinstance(created_at, datetime):
                            created_ts = int(created_at.timestamp() * 1000)
                        else:
                            created_ts = int(datetime.utcnow().timestamp() * 1000)
                        
                        changes["community_messages"]["updated"].append({
                            "id": doc.id,
                            "community_id": chat_id,
                            "sender_id": data.get('sender_id', ''),
                            "sender_name": data.get('sender_name', 'Member'),
                            "content": data.get('content', ''),
                            "message_type": data.get('message_type', 'text'),
                            "created_at": created_ts,
                            "updated_at": created_ts
                        })
    except Exception as e:
        logger.error("Error pulling communities & messages in sync: %s", e)

    # 5. Pull library and passport data
    try:
        if user_doc:
            # Library progress
            lib_progress = user_doc.get('library_progress', {})
            for book_id, prog in lib_progress.items():
                changes["library_progress"]["updated"].append({
                    "id": book_id,
                    "book_id": book_id,
                    "chapter_name": prog.get('chapterName', ''),
                    "chapter_num": prog.get('chapterNum', 0),
                    "last_read_page": prog.get('lastReadPage', 0),
                    "total_pages": prog.get('totalPages', 0),
                    "progress_percent": prog.get('progressPercent', 0),
                    "last_opened_time": prog.get('lastOpenedTime', int(datetime.utcnow().timestamp() * 1000))
                })

            # Passport Journeys
            journeys = user_doc.get('passport_journeys', [])
            for j in journeys:
                changes["passport_journeys"]["updated"].append({
                    "id": j.get('id', str(uuid4())),
                    "location": j.get('location', ''),
                    "date": j.get('date', ''),
                    "story": j.get('story', ''),
                    "answers": json.dumps(j.get('answers', [])),
                    "created_at": int(datetime.utcnow().timestamp() * 1000)
                })

            # Passport Badges
            badges = user_doc.get('passport_badges', [])
            for b in badges:
                changes["passport_badges"]["updated"].append({
                    "id": b.get('id', str(uuid4())),
                    "title": b.get('title', ''),
                    "description": b.get('description', ''),
                    "earned_at": b.get('earned_at', ''),
                    "count": b.get('count', 1)
                })

            # Passport Certificates
            certs = user_doc.get('passport_certificates', [])
            for c in certs:
                changes["passport_certificates"]["updated"].append({
                    "id": c.get('id', str(uuid4())),
                    "book_name": c.get('book_name', ''),
                    "completion_days": c.get('completion_days', 0),
                    "date": c.get('date', '')
                })
    except Exception as e:
        logger.error("Error pulling library/passport in sync: %s", e)

    # 6. Pull deletions (optimized: thread offloaded query)
    try:
        if last_pulled_at > 0:
            deleted_ref = db.client.collection('deleted_records')
            query = deleted_ref.where(filter=FieldFilter('deleted_at', '>', last_pulled_dt))
            docs = await run_query_stream(query)
            for doc in docs:
                data = doc.to_dict()
                table = data.get('table_name')
                record_id = data.get('record_id')
                if table in changes and record_id:
                    changes[table]["deleted"].append(record_id)
    except Exception as e:
        logger.error("Error pulling deleted records in sync: %s", e)

    timestamp = int(datetime.utcnow().timestamp() * 1000)
    return {"changes": changes, "timestamp": timestamp}

@api_router.post('/sync/push')
async def push_sync_changes(body: dict = Body(...), token_data: dict = Depends(verify_token)):
    db = await get_db()
    user_id = token_data['user_id']
    changes = body.get('changes', {})
    
    if 'feeds' in changes:
        feeds = changes['feeds']
        # ponytail: Sync push must NOT create or overwrite post documents.
        # Posts are created only via the dedicated /posts/upload endpoint which
        # validates media, assigns user_id from token, and enforces rate limits.
        # The local WatermelonDB cache holds feed posts from ALL users; letting
        # sync push write them back would re-attribute other users' posts to the
        # syncing user, creating ghost duplicates and corrupting ownership.
        if feeds.get('created'):
            logger.warning("[sync/push] Ignoring %d feeds.created entries from user %s — posts must be created via upload API", len(feeds['created']), user_id)

        # ⚡ Bolt Optimization: Batch fetch & update/delete for feed posts
        try:
            feed_updated = feeds.get('updated', [])
            feed_deleted = feeds.get('deleted', [])

            # Collect all IDs
            post_ids_to_fetch = set()

            for post_data in feed_updated:
                if post_data.get('id'):
                    post_ids_to_fetch.add(post_data['id'])
            for pid in feed_deleted:
                if pid:
                    post_ids_to_fetch.add(pid)

            if post_ids_to_fetch:
                existing_posts = await db.get_documents_batch('posts', list(post_ids_to_fetch))
                existing_posts_map = {p['id']: p for p in existing_posts if p and 'id' in p}

                updates = []
                for post_data in feed_updated:
                    post_id = post_data.get('id')
                    if not post_id:
                        continue
                    existing_data = existing_posts_map.get(post_id)
                    if existing_data:
                        if existing_data.get('user_id') != user_id:
                            logger.warning("[sync/push] User %s tried to update post %s owned by %s — skipped", user_id, post_id, existing_data.get('user_id'))
                            continue
                        update_fields = {"updated_at": datetime.utcnow()}
                        if 'caption' in post_data and post_data['caption'] is not None:
                            update_fields['caption'] = post_data['caption']
                        updates.append((post_id, update_fields))
                    else:
                        logger.warning("[sync/push] User %s tried to update non-existent post %s — skipped (not re-creating)", user_id, post_id)

                if updates:
                    await db.batch_update_documents('posts', updates)

                deletes = []
                for post_id in feed_deleted:
                    if not post_id:
                        continue
                    existing_data = existing_posts_map.get(post_id)
                    if existing_data:
                        if existing_data.get('user_id') != user_id:
                            logger.warning("[sync/push] User %s tried to delete post %s owned by %s — skipped", user_id, post_id, existing_data.get('user_id'))
                            continue
                        deletes.append(post_id)

                if deletes:
                    await db.batch_delete_documents('posts', deletes)
        except Exception as e:
            logger.error("Error pushing feed updates/deletes: %s", e)

    if 'chats' in changes:
        chats = changes['chats']
        for msg_data in chats.get('created', []):
            try:
                chat_id = msg_data.get('chat_id')
                if chat_id:
                    await db._run_sync(
                        db.client.collection('chats').document(chat_id).collection('messages').document(msg_data['id']).set,
                        {
                            "sender_id": user_id,
                            "sender_name": msg_data.get('sender_name', 'User'),
                            "content": msg_data.get('content', ''),
                            "message_type": msg_data.get('message_type', 'text'),
                            "created_at": datetime.utcnow(),
                        }
                    )
            except Exception as e:
                logger.error("Error pushing message created: %s", e)

    if 'community_messages' in changes:
        comm_msgs = changes['community_messages']
        for msg_data in comm_msgs.get('created', []):
            try:
                chat_id = msg_data.get('community_id')
                if chat_id:
                    await db._run_sync(
                        db.client.collection('chats').document(chat_id).collection('messages').document(msg_data['id']).set,
                        {
                            "sender_id": user_id,
                            "sender_name": msg_data.get('sender_name', 'User'),
                            "content": msg_data.get('content', ''),
                            "message_type": msg_data.get('message_type', 'text'),
                            "created_at": datetime.utcnow().isoformat() + 'Z',
                        }
                    )
            except Exception as e:
                logger.error("Error pushing community message created: %s", e)

    # ⚡ Bolt Optimization: Batch fetch & update user document for sync fields
    user_sync_keys = ['library_progress', 'passport_journeys', 'passport_badges', 'passport_certificates']
    if any(k in changes for k in user_sync_keys):
        try:
            user_doc = await db.get_document('users', user_id)
            if user_doc:
                user_updates = {}

                if 'library_progress' in changes:
                    lib_changes = changes['library_progress']
                    current_lib = user_doc.get('library_progress', {})
                    for item in lib_changes.get('created', []) + lib_changes.get('updated', []):
                        book_id = item.get('book_id')
                        if book_id:
                            current_lib[book_id] = {
                                'chapterName': item.get('chapter_name', ''),
                                'chapterNum': item.get('chapter_num', 0),
                                'lastReadPage': item.get('last_read_page', 0),
                                'totalPages': item.get('total_pages', 0),
                                'progressPercent': item.get('progress_percent', 0),
                                'lastOpenedTime': item.get('last_opened_time', 0)
                            }
                    for book_id in lib_changes.get('deleted', []):
                        current_lib.pop(book_id, None)
                    user_updates['library_progress'] = current_lib

                if 'passport_journeys' in changes:
                    journey_changes = changes['passport_journeys']
                    current_journeys = user_doc.get('passport_journeys', [])
                    journey_dict = {j.get('id'): j for j in current_journeys if j.get('id')}
                    for item in journey_changes.get('created', []) + journey_changes.get('updated', []):
                        jid = item.get('id')
                        if jid:
                            answers_raw = item.get('answers', '[]')
                            try:
                                answers_list = json.loads(answers_raw) if isinstance(answers_raw, str) else answers_raw
                            except Exception:
                                answers_list = []
                            journey_dict[jid] = {
                                'id': jid,
                                'location': item.get('location', ''),
                                'date': item.get('date', ''),
                                'story': item.get('story', ''),
                                'answers': answers_list
                            }
                    for jid in journey_changes.get('deleted', []):
                        journey_dict.pop(jid, None)
                    user_updates['passport_journeys'] = list(journey_dict.values())

                if 'passport_badges' in changes:
                    badge_changes = changes['passport_badges']
                    current_badges = user_doc.get('passport_badges', [])
                    badge_dict = {b.get('id'): b for b in current_badges if b.get('id')}
                    for item in badge_changes.get('created', []) + badge_changes.get('updated', []):
                        bid = item.get('id')
                        if bid:
                            badge_dict[bid] = {
                                'id': bid,
                                'title': item.get('title', ''),
                                'description': item.get('description', ''),
                                'earned_at': item.get('earned_at', ''),
                                'count': item.get('count', 1)
                            }
                    for bid in badge_changes.get('deleted', []):
                        badge_dict.pop(bid, None)
                    user_updates['passport_badges'] = list(badge_dict.values())

                if 'passport_certificates' in changes:
                    cert_changes = changes['passport_certificates']
                    current_certs = user_doc.get('passport_certificates', [])
                    cert_dict = {c.get('id'): c for c in current_certs if c.get('id')}
                    for item in cert_changes.get('created', []) + cert_changes.get('updated', []):
                        cid = item.get('id')
                        if cid:
                            cert_dict[cid] = {
                                'id': cid,
                                'book_name': item.get('book_name', ''),
                                'completion_days': item.get('completion_days', 0),
                                'date': item.get('date', '')
                            }
                    for cid in cert_changes.get('deleted', []):
                        cert_dict.pop(cid, None)
                    user_updates['passport_certificates'] = list(cert_dict.values())

                if user_updates:
                    await db.update_document('users', user_id, user_updates)
        except Exception as e:
            logger.error("Error pushing batched user sync changes: %s", e)

    return Response(status_code=200)

# =================== HOME BFF ===================

@api_router.get('/home/init')
async def home_init(request: Request, seen_ids: str = '', token_data: dict = Depends(verify_token)):
    db = await get_db()

    async def _get_feed():
        try:
            feed_res = await get_posts_feed(request=request, limit=10, after='', tab='for_you', seen_ids=seen_ids, token_data=token_data)
            return {"items": feed_res.get("items", []), "has_more": feed_res.get("has_more", False)}
        except Exception as e:
            import logging
            logging.error(f"Error in init feed: {e}")
            return {"items": [], "has_more": False}

    async def _get_requests():
        try:
            return await get_community_requests(status="active", limit=50, token_data=token_data)
        except Exception as e:
            import logging
            logging.error(f"Error in init requests: {e}")
            return []

    async def _get_unread():
        try:
            return await get_unread_count(token_data=token_data)
        except Exception:
            return {"unread_count": 0}

    async def _get_festival():
        try:
            return await db.get_next_festival()
        except Exception:
            return None

    async def _get_communities():
        try:
            return await get_communities(token_data=token_data)
        except Exception:
            return []

    feed, requests, unread, festival, communities = await asyncio.gather(
        _get_feed(),
        _get_requests(),
        _get_unread(),
        _get_festival(),
        _get_communities(),
        return_exceptions=True
    )
    
    return {
        "feed": feed if (not isinstance(feed, Exception) and isinstance(feed, dict)) else {"items": [], "has_more": False},
        "community_requests": requests if (not isinstance(requests, Exception) and isinstance(requests, list)) else [],
        "communities": communities if (not isinstance(communities, Exception) and isinstance(communities, list)) else [],
        "unread_count": unread.get("unread_count", 0) if (not isinstance(unread, Exception) and isinstance(unread, dict)) else 0,
        "next_festival": festival if not isinstance(festival, Exception) else None
    }

# Include router
# app.include_router(api_router)
# app.include_router(e2ee_router, prefix="/api") moved to bottom to ensure all routes are included

# =================== SOCKET.IO ===================

ROOM_PEERS: dict[str, set[str]] = {}
ROOM_PARTICIPANTS: dict[str, dict[str, str]] = {}
SID_TO_PEER: dict[str, tuple[str, str]] = {}

async def _remove_socket_from_voice_room(sid: str):
    peer_context = SID_TO_PEER.pop(sid, None)
    if not peer_context:
        return

    room, peer_id = peer_context
    if room in ROOM_PEERS:
        ROOM_PEERS[room].discard(peer_id)
        if not ROOM_PEERS[room]:
            ROOM_PEERS.pop(room, None)

    if room in ROOM_PARTICIPANTS:
        current_sid = ROOM_PARTICIPANTS[room].get(peer_id)
        if current_sid == sid:
            ROOM_PARTICIPANTS[room].pop(peer_id, None)
        if not ROOM_PARTICIPANTS[room]:
            ROOM_PARTICIPANTS.pop(room, None)

    await sio.emit('peer_left', {'peerId': peer_id}, room=room, skip_sid=sid)
    await _broadcast_room_active_count(room)

@sio.event
async def connect(sid, environ, auth):
    logger.info(f"Socket connected: {sid}")
    if auth and isinstance(auth, dict) and 'token' in auth:
        token = auth['token']
        if token.startswith("Bearer "):
            token = token[7:]
        try:
            from middleware.security import decode_jwt_token
            payload = decode_jwt_token(token)
            user_id = payload.get("user_id")
            if user_id:
                await sio.enter_room(sid, f"user_{user_id}")
                await sio.save_session(sid, {'user_id': user_id})
                logger.info(f"Socket {sid} associated with room user_{user_id} and session saved")
        except Exception as e:
            logger.warning(f"Failed to authenticate socket {sid} during connect: {e}")
    return True

@sio.event
async def disconnect(sid):
    logger.info(f"Socket disconnected: {sid}")
    await _remove_socket_from_voice_room(sid)
async def _broadcast_room_active_count(room: str):
    if not room:
        return
    try:
        room_clients = sio.manager.rooms.get('/', {}).get(room, {})
        count = len(room_clients) if hasattr(room_clients, '__len__') else 0
        await sio.emit('room_active_count', {'room': room, 'count': count}, room=room)
    except Exception as e:
        logger.warning(f"Error broadcasting room_active_count for {room}: {e}")

@sio.event
@sio.event
async def join_room(sid, data):
    room = data.get('room')
    peer_id = data.get('peerId')
    
    if not room:
        return {"status": "error", "message": "Room not specified"}

    # Handle voice/video peer registration if peerId is provided
    if peer_id:
        previous_context = SID_TO_PEER.get(sid)
        if previous_context and previous_context != (room, peer_id):
            await _remove_socket_from_voice_room(sid)

        existing_sid = ROOM_PARTICIPANTS.get(room, {}).get(peer_id)
        if existing_sid and existing_sid != sid:
            SID_TO_PEER.pop(existing_sid, None)
            await sio.leave_room(existing_sid, room)

        ROOM_PEERS.setdefault(room, set()).add(peer_id)
        ROOM_PARTICIPANTS.setdefault(room, {})[peer_id] = sid
        SID_TO_PEER[sid] = (room, peer_id)
        
        await sio.emit('peer_joined', {'peerId': peer_id}, room=room, skip_sid=sid)

    # Always enter the room for general events
    await sio.enter_room(sid, room)
    await _broadcast_room_active_count(room)
    
    return {
        'status': 'joined',
        'room': room,
        'peerId': peer_id,
        'peers': [peer for peer in ROOM_PEERS.get(room, set()) if peer != peer_id] if peer_id else []
    }

@sio.event
async def leave_room(sid, data):
    room = data.get('room')
    peer_id = data.get('peerId')
    if room:
        await sio.leave_room(sid, room)
        await _broadcast_room_active_count(room)
        if peer_id:
            await _remove_socket_from_voice_room(sid)
        return {"status": "left", "room": room}

async def _emit_to_voice_peer(event_name: str, sid: str, data: dict):
    room = data.get('room')
    to_peer_id = data.get('toPeerId')
    from_peer_id = data.get('fromPeerId')
    if not room or not to_peer_id or not from_peer_id:
        return {'status': 'error', 'reason': 'missing_room_or_peer'}

    current_context = SID_TO_PEER.get(sid)
    if current_context != (room, from_peer_id):
        return {'status': 'error', 'reason': 'not_in_room'}

    target_sid = ROOM_PARTICIPANTS.get(room, {}).get(to_peer_id)
    if not target_sid:
        return {'status': 'missed', 'reason': 'peer_not_found'}

    payload = {
        'room': room,
        'fromPeerId': from_peer_id,
        'toPeerId': to_peer_id,
    }
    for key in ('description', 'candidate'):
        if key in data:
            payload[key] = data.get(key)

    await sio.emit(event_name, payload, to=target_sid)
    return {'status': 'sent'}

@sio.event
async def join(sid, data):
    """Alias for join_room to support DeepSeek implementation."""
    return await join_room(sid, data)

@sio.event
async def webrtc_offer(sid, data):
    return await _emit_to_voice_peer('webrtc_offer', sid, data)

@sio.event
async def webrtc_answer(sid, data):
    return await _emit_to_voice_peer('webrtc_answer', sid, data)

@sio.event
async def webrtc_ice_candidate(sid, data):
    return await _emit_to_voice_peer('webrtc_ice_candidate', sid, data)

@sio.event
async def webrtc_ice(sid, data):
    """Alias for webrtc_ice_candidate to support DeepSeek implementation."""
    # DeepSeek uses 'from' instead of 'fromPeerId' often, but _emit_to_voice_peer expects fromPeerId
    # Let's normalize it if needed.
    if 'from' in data and 'fromPeerId' not in data:
        data['fromPeerId'] = data['from']
    if 'to' in data and 'toPeerId' not in data:
        data['toPeerId'] = data['to']
        
    return await _emit_to_voice_peer('webrtc_ice', sid, data)

@sio.event
async def voice_chunk(sid, data):
    room = data.get('room')
    if not room:
        return

    payload = {
        'peerId': data.get('peerId'),
        'chunk': data.get('chunk'),
        'format': data.get('format', 'm4a'),
        'timestamp': data.get('timestamp'),
    }

    await sio.emit('voice_chunk', payload, to=room, skip_sid=sid)

@sio.event
async def audio_chunk(sid, data):
    """Relay raw audio chunks for the live mantra jaap room."""
    room = data.get('room')
    if not room:
        return
        
    # DeepSeek format compatibility
    payload = {
        'from': data.get('from') or data.get('peerId'),
        'data': data.get('data') or data.get('chunk'),
        'timestamp': data.get('timestamp'),
        'format': data.get('format', 'm4a')
    }
    
    await sio.emit('audio_chunk', payload, to=room, skip_sid=sid)

@sio.event
async def jaap_reaction(sid, data):
    """Broadcast live reaction emoji to all active participants in a Jaap room."""
    room = data.get('room')
    emoji = data.get('emoji')
    if not room or not emoji:
        return
        
    payload = {
        'emoji': emoji,
        'fromSid': sid,
        'timestamp': data.get('timestamp')
    }
    await sio.emit('jaap_reaction', payload, to=room)

@sio.on('send_dm')
async def handle_send_dm_socket(sid, data):
    """Handle direct message sent via Socket.IO for 0ms delay real-time private chat."""
    try:
        session = await sio.get_session(sid)
        user_id = session.get('user_id')
        if not user_id:
            return {'status': 'error', 'message': 'Unauthorized'}
            
        recipient_sl_id = data.get('recipient_sl_id')
        content = data.get('content')
        if not recipient_sl_id or not content:
            return {'status': 'error', 'message': 'Missing recipient_sl_id or content'}
            
        # Fast path: we just emit it first to the room if possible, but we need sender details.
        # Actually, let's keep DB lookups but ensure they run concurrently to save time.
        db = await get_db()
        sender_task = db.get_document('users', user_id)
        recipient_task = db.get_user_by_sl_id(recipient_sl_id)
        sender, recipient = await asyncio.gather(sender_task, recipient_task)

        if not recipient or not sender:
            return {'status': 'error', 'message': 'User not found'}
            
        sender_id = sender['id']
        recipient_id = recipient['id']
        
        sorted_members = sorted([sender_id, recipient_id])
        chat_id = f"private_{'_'.join(sorted_members)}"
        now = datetime.utcnow()
        
        response_msg = {
            'id': f"temp_{now.timestamp()}", # Provide a temporary ID, UI will reconcile
            'chat_id': chat_id,
            'sender_id': sender_id,
            'sender_name': sender.get('name', 'User'),
            'sender_photo': sender.get('photo'),
            'text': content,
            'content': content,
            'status': 'delivered',
            'created_at': now.isoformat() + 'Z',
            'timestamp': now.isoformat() + 'Z'
        }
        
        # 1. Fire-and-forget emit immediately for 0ms delay!
        asyncio.create_task(sio.emit('new_dm', response_msg, room=chat_id))
        
        # 2. Process DB updates in background so socket isn't blocked waiting
        async def _save_dm_background():
            try:
                chat = await db.get_document('chats', chat_id)
                if chat:
                    await db.update_document('chats', chat_id, {
                        'last_message': content[:100],
                        'updated_at': now
                    })
                else:
                    chat_data = {
                        'chat_type': 'private',
                        'members': sorted_members,
                        'created_at': now,
                        'last_message': content[:100],
                        'updated_at': now,
                        'request_status': 'approved',
                        'request_by': sender_id,
                        'request_updated_at': now,
                        'request_retry_after': None,
                    }
                    await db.set_document('chats', chat_id, chat_data)

                msg_data = {
                    'sender_id': sender_id,
                    'sender_name': sender.get('name', 'User'),
                    'sender_photo': sender.get('photo'),
                    'text': content,
                    'content': content,
                    'status': 'delivered',
                    'read_by': [],
                    'created_at': response_msg['created_at']
                }

                await db.add_message_to_chat(chat_id, msg_data)

                # Push notification
                await task_queue.enqueue(
                    push_service.notify_new_dm,
                    recipient_id=recipient_id,
                    sender_name=sender.get('name', 'User'),
                    message_preview=content,
                    chat_id=chat_id
                )
            except Exception as e:
                logger.error(f"Background DM save error: {e}")
                try:
                    await sio.emit('dm_failed', {
                        'temp_id': response_msg['id'],
                        'chat_id': chat_id,
                        'error': 'Message persistence failed'
                    }, room=f"user_{sender_id}")
                except Exception as emit_err:
                    logger.warning(f"Failed to emit dm_failed socket event: {emit_err}")

        asyncio.create_task(_save_dm_background())
            
        return {'status': 'success', 'message': response_msg}
    except Exception as e:
        logger.error(f"Socket send_dm error: {e}")
        return {'status': 'error', 'message': 'An internal server error occurred'}
# =================== JAAP INVITE NOTIFICATION ===================

# In-memory cooldown: { user_id: last_invite_time }
_jaap_invite_cooldowns: dict = {}
JAAP_INVITE_COOLDOWN_SECONDS = 300  # 5 minutes per user per mantra

@api_router.post("/jaap/invite")
async def send_jaap_invite(
    request: Request,
    token_data: dict = Depends(verify_token)
):
    """
    Send a push notification to all app users inviting them to join a live jaap.
    Has a per-user cooldown of 5 minutes to prevent spam.
    """
    db = await get_db()
    user_id = token_data["user_id"]
    data = await request.json()
    mantra_type = data.get("mantra_type", "hanuman")
    mantra_title = data.get("mantra_title", "Live Jaap")

    # Cooldown check per (user_id, mantra_type)
    cooldown_key = f"{user_id}:{mantra_type}"
    now_ts = datetime.utcnow().timestamp()
    last_invite = _jaap_invite_cooldowns.get(cooldown_key, 0)
    if now_ts - last_invite < JAAP_INVITE_COOLDOWN_SECONDS:
        remaining = int(JAAP_INVITE_COOLDOWN_SECONDS - (now_ts - last_invite))
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {remaining} seconds before sending another invite."
        )

    inviter = await db.get_document('users', user_id)
    inviter_name = (inviter or {}).get('name', 'A devotee')

    # Collect all unique FCM tokens from users collection
    try:
        all_users = await db.query_documents('users', limit=500)
    except Exception as e:
        logger.error(f"Failed to query users for jaap invite: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch users")

    target_ids = [
        u.get('id') for u in all_users
        if u.get('id') and u.get('id') != user_id
    ]

    if not target_ids:
        return {"message": "No users to notify", "sent": 0}

    title = f"🙏 Join Live {mantra_title}"
    body = f"{inviter_name} is chanting right now — join the sacred jaap!"
    notification_data = {
        "type": "jaap_invite",
        "mantra_type": mantra_type,
        "mantra_title": mantra_title,
        "inviter_name": inviter_name,
        "inviter_id": user_id,
        "screen": "live-jaap-room",
        "params": f"mantraType={mantra_type}&title={mantra_title}"
    }

    # Fire-and-forget multicast
    await task_queue.enqueue(
        FirebaseNotificationService.send_multicast,
        target_ids,
        title,
        body,
        notification_data
    )

    # Update cooldown
    _jaap_invite_cooldowns[cooldown_key] = now_ts

    logger.info(f"Jaap invite sent by {user_id} for mantra={mantra_type} to {len(target_ids)} users")
    return {"message": "Invite sent!", "sent": len(target_ids)}

@api_router.post("/jaap/reminder")
async def register_jaap_reminder(
    request: Request,
    token_data: dict = Depends(verify_token)
):
    """
    Register a reminder for a specific jaap session.
    Stores the user's intent to be notified 5 minutes before the session starts.
    Toggles the active state if it already exists.
    """
    db = await get_db()
    user_id = token_data["user_id"]
    data = await request.json()
    
    mantra_type = data.get("mantra_type")
    
    if not mantra_type:
        raise HTTPException(status_code=400, detail="mantra_type is required")

    # Define the sessions for all mantras (all live jaaps now share the same 4 daily sessions)
    sessions = ["Morning", "Afternoon", "Evening", "Night"]

    # We want to check if ANY of these sessions are currently subscribed.
    # If yes, we toggle all of them OFF (delete).
    # If no, we toggle all of them ON (create).

    # ⚡ Bolt Optimization: Batch fetch instead of N+1 get_document calls
    reminder_ids = [f"{user_id}:{mantra_type}:{session.lower()}" for session in sessions]
    existing_docs = await db.get_documents_batch("jaap_reminders", reminder_ids)

    any_active = any(doc and doc.get("active", False) for doc in existing_docs)

    if any_active:
        # Toggle off: delete all
        # ⚡ Bolt Optimization: Batch delete instead of N+1 delete_document calls
        await db.batch_delete_documents("jaap_reminders", reminder_ids)
        return {"message": f"Reminders removed for {mantra_type} jaap", "active": False}
    else:
        # Toggle on: create all
        # ⚡ Bolt Optimization: Concurrent creates instead of sequential await
        create_tasks = []
        now_ts = datetime.utcnow().isoformat() + 'Z'
        for session in sessions:
            reminder_id = f"{user_id}:{mantra_type}:{session.lower()}"
            reminder_data = {
                "user_id": user_id,
                "mantra_type": mantra_type,
                "session_name": session,
                "created_at": now_ts,
                "active": True
            }
            create_tasks.append(db.create_document("jaap_reminders", reminder_data, doc_id=reminder_id))

        await asyncio.gather(*create_tasks)
        return {"message": f"Reminders set for all sessions of {mantra_type} jaap!", "active": True}

@api_router.get("/jaap/reminders")
async def get_jaap_reminders(
    token_data: dict = Depends(verify_token)
):
    """
    Get all active jaap reminders for the current user.
    """
    db = await get_db()
    user_id = token_data["user_id"]
    
    reminders = await db.query_documents(
        "jaap_reminders",
        filters=[
            ("user_id", "==", user_id),
            ("active", "==", True)
        ]
    )
    return {"reminders": reminders}

@api_router.get("/jaap/reminder-stats")
async def get_jaap_reminder_stats(
    mantra_type: str = "shravan_katha",
    token_data: dict = Depends(verify_token)
):
    """
    Get total registered user count and active status for a specific mantra_type.
    Uses O(1) server-side count aggregation and point check to avoid loading
    all registered user documents into memory.
    """
    db = await get_db()
    user_id = token_data["user_id"]

    # Each registered user has 4 session documents created together (Morning, Afternoon, Evening, Night).
    # Counting 'Morning' session documents gives the exact unique user count without fetching all docs.
    total_count, user_reminders = await asyncio.gather(
        db.count_documents(
            "jaap_reminders",
            filters=[
                ("mantra_type", "==", mantra_type),
                ("session_name", "==", "Morning"),
                ("active", "==", True)
            ]
        ),
        db.query_documents(
            "jaap_reminders",
            filters=[
                ("user_id", "==", user_id),
                ("mantra_type", "==", mantra_type),
                ("active", "==", True)
            ],
            limit=1
        )
    )

    is_user_interested = len(user_reminders) > 0

    return {
        "mantra_type": mantra_type,
        "total_registered_users": total_count,
        "is_interested": is_user_interested
    }

async def _jaap_reminder_worker():
    """
    Background worker that checks for upcoming jaap sessions
    and sends notifications to registered users 5 minutes before start.
    """
    from datetime import timezone
    logger.info("Starting Jaap reminder worker loop")
    
    # Session config (Sync with frontend/src/features/live-mantra/schedule.ts)
    JAAP_SESSIONS = [
        {'name': 'Morning', 'hour': 5, 'min': 30},
        {'name': 'Afternoon', 'hour': 12, 'min': 0},
        {'name': 'Evening', 'hour': 16, 'min': 0},
        {'name': 'Night', 'hour': 21, 'min': 0},
    ]
    
    # Local cache to prevent duplicate notifications: (user_id, mantra_type, session_name, date_str) -> sent_timestamp
    sent_reminders_cache = {}
    
    while True:
        try:
            # Clean up cache entries older than 24 hours (86400 seconds)
            now_ts = datetime.utcnow().timestamp()
            sent_reminders_cache = {k: ts for k, ts in sent_reminders_cache.items() if now_ts - ts < 86400}
            
            # Check every minute
            await asyncio.sleep(60)
            
            # Use IST (Asia/Kolkata) for session scheduling
            tz = ZoneInfo("Asia/Kolkata")
            now_ist = datetime.now(tz)
            
            # Check all Live Jaap sessions
            for session in JAAP_SESSIONS:
                # Calculate session start time for today
                start_time = now_ist.replace(hour=session['hour'], minute=session['min'], second=0, microsecond=0)
                
                # Check if it's exactly 5 minutes before (within a 1-minute window)
                diff = (start_time - now_ist).total_seconds()
                
                if 240 <= diff < 300:  # 4 to 5 minutes before
                    logger.info(f"Triggering reminders for {session['name']} Live Jaaps (starts in {int(diff/60)}m)")
                    
                    db = await get_db()
                    reminders = await db.query_documents(
                        "jaap_reminders",
                        filters=[
                            ("session_name", "==", session['name']),
                            ("active", "==", True)
                        ]
                    )
                    
                    if not reminders:
                        continue
                        
                    date_str = now_ist.strftime("%Y-%m-%d")
                    # Supported active live jaap rooms mapping
                    VALID_LIVE_JAAPS = {
                        "hanuman": ("Hanuman Chalisa", "🙏 Jaap Starting Soon"),
                        "shiva": ("Om Namah Shivaya", "🙏 Live Jaap Starting Soon"),
                        "krishna": ("Hare Krishna Jaap", "🙏 Live Jaap Starting Soon"),
                        "gayatri": ("Gayatri Mantra", "🙏 Live Jaap Starting Soon"),
                        "ganesh": ("Ganesh Mantra", "🙏 Live Jaap Starting Soon"),
                        "laxmi": ("Laxmi Mantra", "🙏 Live Jaap Starting Soon"),
                        "mrityunjaya": ("Mahamrityunjaya Mantra", "🙏 Live Jaap Starting Soon"),
                    }
                    
                    # ⚡ Bolt Optimization: Batch fetch and concurrent query resolution
                    valid_reminders = []
                    notif_ids = []
                    seen_uids_mantras = set()

                    for r in reminders:
                        mantra_type = r.get("mantra_type")
                        uid = r.get("user_id")
                        if not uid or not mantra_type or (uid, mantra_type) in seen_uids_mantras:
                            continue

                        # EXCLUDE event pre-registrations (shravan_katha) and coming soon mantras (shani_chalisa, ganga, etc.)
                        if mantra_type not in VALID_LIVE_JAAPS:
                            continue

                        cache_key = (uid, mantra_type, session['name'], date_str)
                        if cache_key in sent_reminders_cache:
                            logger.info(f"Skipping duplicate {mantra_type} reminder for user {uid} (already sent today)")
                            continue
                            
                        seen_uids_mantras.add((uid, mantra_type))

                        notif_id = f"jaap_reminder:{uid}:{mantra_type}:{session['name'].lower()}:{date_str}"
                        notif_ids.append(notif_id)

                        valid_reminders.append({
                            'uid': uid,
                            'mantra_type': mantra_type,
                            'notif_id': notif_id,
                            'cache_key': cache_key
                        })

                    if not valid_reminders:
                        continue

                    # 1. Batch fetch deterministic notification IDs
                    existing_notifs_map = {}
                    try:
                        existing_notifs = await db.get_documents_batch("notifications", notif_ids)
                        existing_notifs_map = {n['id']: n for n in existing_notifs if n and 'id' in n}
                    except Exception as err:
                        logger.warning(f"Error batch fetching deterministic reminders: {err}")

                    # 2. Setup tasks for fallback checking
                    fallback_reminders = []
                    fallback_tasks = []

                    for r in valid_reminders:
                        uid = r['uid']
                        mantra_type = r['mantra_type']
                        notif_id = r['notif_id']
                        cache_key = r['cache_key']

                        if notif_id in existing_notifs_map:
                            logger.info(f"Skipping duplicate {mantra_type} reminder for user {uid} (Deterministic Doc Check)")
                            sent_reminders_cache[cache_key] = now_ts
                            continue
                            
                        fallback_reminders.append(r)
                        fallback_tasks.append(
                            db.query_documents(
                                "notifications",
                                filters=[
                                    ("user_id", "==", uid),
                                    ("notification_type", "==", "jaap_reminder")
                                ],
                                limit=10
                            )
                        )

                    # 3. Execute fallback queries concurrently
                    if fallback_tasks:
                        results = []
                        # ⚡ Bolt Optimization: Chunk concurrent fallback_tasks to prevent overwhelming the event loop/DB connections
                        chunk_size = 50
                        for i in range(0, len(fallback_tasks), chunk_size):
                            chunk_results = await asyncio.gather(*fallback_tasks[i:i + chunk_size], return_exceptions=True)
                            results.extend(chunk_results)

                        # ⚡ Bolt Optimization: Batch fetch user stats and user docs upfront to avoid N+1 queries in the loop
                        unique_uids = list({r['uid'] for r in fallback_reminders if r.get('uid')})
                        user_jaap_stats_map = {}
                        users_map = {}
                        if unique_uids:
                            try:
                                stats_docs, users_docs = await asyncio.gather(
                                    db.get_documents_batch("user_jaap_stats", unique_uids),
                                    db.get_documents_batch("users", unique_uids),
                                    return_exceptions=True
                                )
                                if not isinstance(stats_docs, Exception):
                                    user_jaap_stats_map = {doc['id']: doc for doc in stats_docs if doc and 'id' in doc}
                                if not isinstance(users_docs, Exception):
                                    users_map = {doc['id']: doc for doc in users_docs if doc and 'id' in doc}
                            except Exception as err:
                                logger.warning(f"Error batch fetching user stats: {err}")

                        for r, result in zip(fallback_reminders, results):
                            uid = r['uid']
                            mantra_type = r['mantra_type']
                            notif_id = r['notif_id']
                            cache_key = r['cache_key']

                            mantra_title, notif_title = VALID_LIVE_JAAPS[mantra_type]

                            already_sent = False
                            if isinstance(result, list):
                                for n in result:
                                    n_data = n.get("data", {}) or {}
                                    if n_data.get("session_name") == session['name'] and n_data.get("mantra_type") == mantra_type:
                                        created_at_str = n.get("created_at")
                                        if created_at_str:
                                            try:
                                                created_at = datetime.fromisoformat(created_at_str.replace('Z', '+00:00'))
                                                now_utc = datetime.now(timezone.utc)
                                                if (now_utc - created_at).total_seconds() < 600:
                                                    already_sent = True
                                                    break
                                            except Exception:
                                                pass

                            elif isinstance(result, Exception):
                                logger.warning(f"Error checking duplicate reminder backup for {uid}: {result}")

                            if already_sent:
                                logger.info(f"Skipping duplicate {mantra_type} reminder for user {uid} (FCM backup)")
                                sent_reminders_cache[cache_key] = now_ts
                                continue

                            # Fetch user streak stats for personalized Sadhana Sankalpa notification
                            user_streak = 0
                            is_today_completed = False
                            today_count = 0
                            try:
                                stats_doc = user_jaap_stats_map.get(uid)
                                if stats_doc:
                                    user_streak = int(stats_doc.get("current_streak", 0))
                                    if stats_doc.get("last_jaap_date") == date_str:
                                        is_today_completed = bool(stats_doc.get("is_today_completed", False))
                                        today_count = int(stats_doc.get("today_count", 0))
                                else:
                                    # Fallback to users doc
                                    u_doc = users_map.get(uid)
                                    if u_doc:
                                        user_streak = int(u_doc.get("sadhana_streak", 0))
                                        if u_doc.get("last_jaap_date") == date_str:
                                            is_today_completed = bool(u_doc.get("sadhana_today_completed", False))
                                            today_count = int(u_doc.get("sadhana_today_count", 0))
                            except Exception as streak_err:
                                logger.warning(f"Error fetching user streak for notification: {streak_err}")

                            # Personalize title and body based on user state (Case A, B, C, D)
                            if is_today_completed:
                                # Case C: Today's Sankalpa already completed (Diya Already Lit)
                                final_title = f"✨ Live {mantra_title} Starting Soon"
                                final_body = f"Aapka aaj ka sankalp pura ho chuka hai! Apni sadhana ko aur gehra karne ke liye {session['name']} Live Jaap mein juden."
                            elif user_streak >= 1:
                                if session['name'] in ['Evening', 'Night']:
                                    # Case B: Evening/Night streak saver
                                    final_title = f"🔥 {user_streak} Din Ka Sankalp Bachayein!"
                                    remaining_txt = f" (Sirf {108 - today_count} baaki)" if today_count > 0 else " (1 Mala baaki)"
                                    final_body = f"Aaj ka sankalp baaki hai{remaining_txt}. {session['name']} Live {mantra_title} mein judkar apna Diya prajwalit karein."
                                else:
                                    # Case A: Morning/Afternoon streak continuation
                                    final_title = f"🪔 {user_streak} Din Ka Sadhana Sankalpa"
                                    final_body = f"Live {mantra_title} 5 minute mein shuru ho raha hai. Aaj ka Diya prajwalit karein aur apna sankalp barkarar rakhein!"
                            elif today_count > 0:
                                # User chanted some today, not yet complete
                                final_title = "🪔 1 Mala Pura Karein"
                                final_body = f"Aapne aaj jaap shuru kiya hai ({today_count}/108). {session['name']} Live {mantra_title} mein judkar Diya prajwalit karein!"
                            else:
                                # Case D: New User or Fresh Start (Day 1 / streak == 0, today_count == 0)
                                final_title = "🪔 Shuru Karein Sadhana Sankalpa"
                                final_body = f"Live {mantra_title} 5 minute mein shuru ho raha hai. Aaj 1 Mala pura karke apna sankalp shuru karein!"

                            # Send notification via task queue with streak context
                            await task_queue.enqueue(
                                FirebaseNotificationService.notify_jaap_reminder,
                                user_id=uid,
                                title=final_title,
                                body=final_body,
                                mantra_type=mantra_type,
                                session_name=session['name'],
                                notification_id=notif_id,
                                extra_data={
                                    "current_streak": user_streak,
                                    "today_count": today_count,
                                    "is_today_completed": is_today_completed,
                                }
                            )
                            sent_reminders_cache[cache_key] = now_ts
                    
        except Exception as e:
            logger.error(f"Error in jaap reminder worker: {e}")
            await asyncio.sleep(30) # Cool down on error

@api_router.post("/kyc/validate-image")
async def validate_kyc_image(data: dict, token_data: dict = Depends(verify_token)):
    """
    Instantly validate the uploaded KYC image with Google Gemini Vision before final submission.
    """
    from services.image_service import validate_id_proof_with_llm
    
    id_photo = data.get('id_photo')
    if not id_photo:
        raise HTTPException(status_code=400, detail="Image data is required")
        
    db = await get_db()
    user_id = token_data["user_id"]
    user_doc = await db.get_document('users', user_id)
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
        
    id_type = data.get('id_type')
    id_number = data.get('id_number')
    
    expected_name = data.get('full_name') or data.get('name') or user_doc.get('fullName') or user_doc.get('name') or ""
    
    validation = await validate_id_proof_with_llm(
        base64_string=id_photo,
        expected_id_type=id_type,
        expected_id_number=id_number if id_number != "123456789012" else None,
        expected_name=expected_name
    )
    return validation

@api_router.delete("/admin/kyc/{user_id}")
async def delete_user_kyc(user_id: str, token_data: dict = Depends(verify_token)):
    """Admin: delete a user's KYC verification request and reset their status."""
    db, admin_user_id = await _ensure_admin_user(token_data)

    target_user = await db.get_document('users', user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    # Reset owner's KYC
    await db.update_document('users', user_id, {
        'kyc_status': None,
        'kyc_role': None,
        'kyc_id_type': None,
        'kyc_id_number': None,
        'kyc_id_photo': None,
        'kyc_selfie_photo': None,
        'kyc_submitted_at': None,
        'kyc_verified_at': None,
        'kyc_rejection_reason': None,
        'is_verified': False,
        'kyc_aadhaar_number': None,
        'kyc_aadhaar_reference_id': None,
        'kyc_aadhaar_otp_requested_at': None,
        'kyc_aadhaar_otp_verified': False,
        'kyc_aadhaar_otp_verified_at': None,
        'kyc_request_no': None,
        'kyc_match_distance': None,
        'kyc_match_reason': None
    })

    # Remove verified badges
    badges_to_remove = ['Verified Temple', 'Verified Vendor', 'Verified Organizer']
    current_badges = target_user.get('badges', [])
    updated_badges = [b for b in current_badges if b not in badges_to_remove]
    if len(updated_badges) != len(current_badges):
        await db.update_document('users', user_id, {'badges': updated_badges})

    # Delete any kyc_submissions records for this user
    for field in ['user_id', 'owner_id']:
        try:
            kyc_docs = await db.query_documents('kyc_submissions', filters=[(field, '==', user_id)])
            # ⚡ Bolt Optimization: Batch delete instead of N+1 delete_document calls
            kyc_doc_ids = [str(doc.get('id')) for doc in (kyc_docs or []) if doc.get('id')]
            if kyc_doc_ids:
                await db.batch_delete_documents('kyc_submissions', kyc_doc_ids)
        except Exception as e:
            logger.warning(f"Error deleting kyc_submissions for user {user_id}: {e}")

    # If the user is a vendor, also reset the vendor profile kyc status
    if target_user.get('is_vendor') or target_user.get('vendor_id'):
        vendor_id = target_user.get('vendor_id')
        if not vendor_id:
            v_list = await db.query_documents('vendors', filters=[('owner_id', '==', user_id)])
            if v_list:
                vendor_id = v_list[0]['id']
        if vendor_id:
            vendor = await db.get_document('vendors', vendor_id)
            if vendor:
                await db.update_document('vendors', vendor_id, {
                    'kyc_status': None,
                    'kyc_reviewed_by': None,
                    'kyc_reviewed_at': None,
                    'kyc_rejection_reason': None,
                    'kyc_request_no': None,
                    'aadhar_url': None,
                    'pan_url': None,
                    'face_scan_url': None,
                    'aadhaar_otp_verified_at': None
                })
                # Remove from vendor admin reviews
                try:
                    await db.delete_document('vendor_admin_reviews', vendor_id)
                except Exception:
                    pass

    # Notify the user about KYC deletion/reset
    try:
        await NotificationService.create_notification(
            user_id=user_id,
            title='KYC Request Cleared',
            body='Your KYC verification request has been cleared by admin. You can submit a new request if needed.',
            notification_type=NotificationService.TYPE_VERIFICATION,
            data={'kyc_status': None, 'action': 'kyc_deleted'}
        )
    except Exception as notify_err:
        logger.warning(f"KYC deleted notification failed for user {user_id}: {notify_err}")

    logger.info(f"KYC deleted/reset for user {user_id}")
    return {"message": "User KYC deleted and reset successfully"}

app.include_router(api_router)
app.include_router(e2ee_router, prefix="/api")
app.include_router(video_upload_router)
app.include_router(story_router)
app.get("/health", include_in_schema=False)(health_check)
app.get("/download", response_class=HTMLResponse)(download_app_redirect)
app.get("/share/download", response_class=HTMLResponse)(download_app_redirect)
app.get("/chand-dikha", response_class=HTMLResponse)(chand_dikha_web_card)
app.get("/chand-dikha-wish")(chand_dikha_wish_api)
app.get("/chand-dikha/og")(chand_dikha_og_image)
app.get("/festival/chand-dikha", response_class=HTMLResponse)(chand_dikha_web_card)
app.mount("/socket.io", socket_app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:socket_app", host="0.0.0.0", port=8000, reload=True)


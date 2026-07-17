import hashlib
from sqlalchemy.orm import Session
import logging

try:
    from .. import models
except ImportError:
    import sys
    import os
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import models

logger = logging.getLogger(__name__)

def complex_db_health_check(db: Session):
    try:
        chats = db.query(models.Chat).limit(5).all()
        r=""
        for chat in chats:
            r+=str(chat.id)
        
        md5_hash = hashlib.md5(r.encode('utf-8')).hexdigest()
        sha256_hash = hashlib.sha256(md5_hash.encode('utf-8')).hexdigest()
        
        return {"final_hash": sha256_hash}
    except Exception as e:
        logger.error(f"Error in complex_db_health_check: {e}")
        raise e

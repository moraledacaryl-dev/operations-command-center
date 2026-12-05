"""Trainer-only encrypted copies for the isolated desktop training profile."""
import json
import os
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session
from .. import models
from ..capabilities import has_capability
from ..database import get_db
from ..training_environment import is_isolated_training
from ..training_transfer import MAX_BYTES, TransferError, export_copy, owned_learning, profile_identity, stage_copy, validate_state
from .api import require_user
from .training_practice import practice_lock

router=APIRouter(prefix='/api/training-transfer',tags=['training'])

def active_state(db):
    raw=os.environ.get('TRAINING_STATE_DIR')
    if not raw or not is_isolated_training(db):raise HTTPException(404,'Available only in the desktop training app.')
    configured=Path(raw)
    if not configured.is_absolute() or configured.is_symlink():raise HTTPException(409,'Training needs trainer review before it can be copied.')
    # Match the native initializer's canonical root (macOS /var aliases /private/var).
    # Symlinked profile, private, upload and database entries remain refused.
    state=configured.resolve();database=Path(db.get_bind().url.database)
    try:validate_state(state,database)
    except (TransferError,ValueError,OSError):raise HTTPException(409,'Training needs trainer review before it can be copied.')
    return state,database

def trainer(user):
    if not has_capability(user.role,'manage_accounts'):raise HTTPException(403,'Ask your trainer to move this training copy.')

def latest_restart(db, user_id, identity):
    if not db.execute(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='training_course_restarts'")).first():return None
    return db.execute(text("SELECT id FROM training_course_restarts WHERE user_id=:user AND profile_id=:profile AND restore_id=:restore ORDER BY rowid DESC LIMIT 1"),{'user':user_id,'profile':identity['id'],'restore':identity.get('restore_id') or ''}).scalar()

@router.get('/profile')
def profile(user:models.User=Depends(require_user),db:Session=Depends(get_db)):
    state,_=active_state(db)
    try:
        identity=profile_identity(state);storage={}
        saved=state/'private/restored-learning-state.json'
        if saved.exists():
            if saved.is_symlink():raise TransferError()
            restored=json.loads(saved.read_text())
            if restored.get('profile_id')!=identity['id'] or restored.get('restore_id')!=identity.get('restore_id'):raise TransferError()
            storage=owned_learning(restored.get('storage',{}),user.id)
        restart_id=latest_restart(db,user.id,identity)
        return {'profile_id':identity['id'],'restore_id':identity.get('restore_id'),'restart_id':restart_id,'storage':{} if restart_id else storage}
    except (TransferError,ValueError,OSError):raise HTTPException(409,'Your training progress needs trainer review.')

class ExportRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    password:SecretStr
    learning_state:dict[str,str]

class RestartRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    confirmation:str=Field(pattern=r'^RESTART$')
    learning_state:dict[str,str]

@router.post('/restart')
def restart(payload:RestartRequest,user:models.User=Depends(require_user),db:Session=Depends(get_db)):
    state,database=active_state(db)
    try:
        identity=profile_identity(state)
        snapshot={'browser':owned_learning(payload.learning_state,user.id),'restored':{}}
        restored=state/'private/restored-learning-state.json'
        if restored.exists():
            if restored.is_symlink():raise TransferError()
            snapshot['restored']=owned_learning(json.loads(restored.read_text()).get('storage',{}),user.id)
        restart_id=str(uuid.uuid4())
        with practice_lock(database):
            db.execute(text("CREATE TABLE IF NOT EXISTS training_course_restarts (id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,profile_id TEXT NOT NULL,restore_id TEXT NOT NULL,snapshot TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"))
            db.execute(text("INSERT INTO training_course_restarts(id,user_id,profile_id,restore_id,snapshot) VALUES (:id,:user,:profile,:restore,:snapshot)"),{'id':restart_id,'user':user.id,'profile':identity['id'],'restore':identity.get('restore_id') or '', 'snapshot':json.dumps(snapshot)})
            db.commit()
        return {'profile_id':identity['id'],'restore_id':identity.get('restore_id'),'restart_id':restart_id,'storage':{}}
    except (TransferError,ValueError,OSError):
        db.rollback()
        raise HTTPException(409,'Your training could not restart. Your previous progress has been kept.')

@router.post('/export')
def export(payload:ExportRequest,user:models.User=Depends(require_user),db:Session=Depends(get_db)):
    trainer(user);state,database=active_state(db)
    try:
        with practice_lock(database):content=export_copy(state,database,payload.password.get_secret_value(),payload.learning_state)
    except TransferError as exc:raise HTTPException(400,str(exc))
    return Response(content,media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename="Operations-Training.hotraining"','Cache-Control':'no-store'})

@router.post('/import')
async def import_copy(file:UploadFile=File(...),password:SecretStr=Form(...),previous_learning:str=Form(...),user:models.User=Depends(require_user),db:Session=Depends(get_db)):
    trainer(user);state,database=active_state(db)
    content=await file.read(MAX_BYTES+1025)
    try:
        previous=json.loads(previous_learning)
        with practice_lock(database):return stage_copy(state,database,password.get_secret_value(),content,previous,Path(__file__).resolve().parents[2])
    except (ValueError,TypeError) as exc:
        raise HTTPException(400,str(exc) if isinstance(exc,TransferError) else 'Could not read the training progress. No copy was opened.')
    finally:await file.close()

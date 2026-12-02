"""Collaborator management endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from uuid import UUID
import logging

from app.database import get_db
from app.models import User, Collaborator, CollaborationInvitation, email_is
from app.schemas import (
    CollaboratorRequest, CollaboratorResponse,
    UpdateAccessLevelRequest, UpdateRelationshipTypeRequest,
    CollaborationInvitationResponse, AcceptInvitationRequest
)
from app.rate_limit import rate_limit
from app.routers.auth import get_current_user
from app.security import encryption
from app.services.email_service import email_service
from datetime import datetime, timedelta
import secrets

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/collaborators", tags=["collaborators"])


@router.get("", response_model=List[CollaboratorResponse])
def list_collaborators(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all collaborations (owned and where user is collaborator)."""
    # Collaborations where current user is the owner
    owned = db.query(Collaborator).filter(
        Collaborator.owner_id == current_user.id,
        Collaborator.is_active == True
    ).all()
    
    # Collaborations where current user is the collaborator
    as_collaborator = db.query(Collaborator).filter(
        Collaborator.collaborator_id == current_user.id,
        Collaborator.is_active == True
    ).all()
    
    result = []
    
    # Add owned collaborations
    for collab in owned:
        collaborator_user = db.query(User).filter(User.id == collab.collaborator_id).first()
        if collaborator_user:
            result.append({
                "id": collab.id,
                "owner_id": collab.owner_id,
                "collaborator_id": collab.collaborator_id,
                "owner_email": current_user.email,
                "owner_name": current_user.name,
                "owner_first_name": current_user.first_name,
                "collaborator_email": collaborator_user.email,
                "collaborator_name": collaborator_user.name,
                "collaborator_first_name": collaborator_user.first_name,
                "access_level": collab.access_level,
                "relationship_type": collab.relationship_type,
                "created_at": collab.created_at,
                "is_active": collab.is_active
            })
    
    # Add collaborations where user is collaborator
    for collab in as_collaborator:
        owner_user = db.query(User).filter(User.id == collab.owner_id).first()
        if owner_user:
            result.append({
                "id": collab.id,
                "owner_id": collab.owner_id,
                "collaborator_id": collab.collaborator_id,
                "owner_email": owner_user.email,
                "owner_name": owner_user.name,
                "owner_first_name": owner_user.first_name,
                "collaborator_email": current_user.email,
                "collaborator_name": current_user.name,
                "collaborator_first_name": current_user.first_name,
                "access_level": collab.access_level,
                "relationship_type": collab.relationship_type,
                "created_at": collab.created_at,
                "is_active": collab.is_active
            })
    
    return result


@router.get("/invitations", response_model=List[CollaborationInvitationResponse])
def list_invitations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List pending invitations sent by the current user."""
    invitations = db.query(CollaborationInvitation).filter(
        CollaborationInvitation.owner_id == current_user.id,
        CollaborationInvitation.is_accepted == False
    ).all()
    
    result = []
    for inv in invitations:
        result.append({
            "id": inv.id,
            "owner_id": inv.owner_id,
            "collaborator_email": inv.collaborator_email,
            "owner_email": current_user.email,
            "owner_name": current_user.name,
            "owner_first_name": current_user.first_name,
            "access_level": inv.access_level,
            "relationship_type": inv.relationship_type,
            "created_at": inv.created_at,
            "expires_at": inv.token_expires_at,
            "is_accepted": inv.is_accepted
        })
    
    return result


# Each invitation sends an email to an address the caller chooses.
_invitation_rate_limit = Depends(rate_limit("invitations", 10, 3600, per="user"))


@router.post("", response_model=CollaborationInvitationResponse, dependencies=[_invitation_rate_limit])
def add_collaborator(
    request: CollaboratorRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a collaboration invitation (collaborator will appear after accepting invitation)."""
    if request.email == current_user.email.lower():
        raise HTTPException(status_code=400, detail="Cannot add yourself as a collaborator")
    
    # Check if user exists (but don't require it - they can sign up later)
    collaborator_user = db.query(User).filter(email_is(User.email, request.email)).first()
    
    # Check if collaboration already exists
    if collaborator_user:
        existing = db.query(Collaborator).filter(
            Collaborator.owner_id == current_user.id,
            Collaborator.collaborator_id == collaborator_user.id,
            Collaborator.is_active == True
        ).first()
        
        if existing:
            raise HTTPException(status_code=400, detail="Collaborator already added")
    
    # Check if there's already a pending invitation
    existing_invitation = db.query(CollaborationInvitation).filter(
        CollaborationInvitation.owner_id == current_user.id,
        email_is(CollaborationInvitation.collaborator_email, request.email),
        CollaborationInvitation.is_accepted == False
    ).first()
    
    if existing_invitation:
        raise HTTPException(status_code=400, detail="Invitation already sent to this email")
    
    # Validate access level
    if request.access_level not in ['viewer', 'editor']:
        raise HTTPException(status_code=400, detail="access_level must be 'viewer' or 'editor'")
    
    # Validate relationship type if provided
    valid_relationship_types = ['Spouse/Partner', 'Child', 'Parent', 'Sibling', 'Financial Advisor']
    if request.relationship_type and request.relationship_type not in valid_relationship_types:
        raise HTTPException(
            status_code=400,
            detail=f"relationship_type must be one of: {', '.join(valid_relationship_types)}"
        )
    
    # Generate secure token (for link, valid 1 day) and code (valid 5 minutes)
    token = secrets.token_urlsafe(32)
    code = ''.join([str(secrets.randbelow(10)) for _ in range(6)])  # 6-digit code
    
    now = datetime.utcnow()
    code_expires_at = now + timedelta(minutes=5)
    token_expires_at = now + timedelta(days=1)
    
    # Create invitation
    invitation = CollaborationInvitation(
        owner_id=current_user.id,
        collaborator_email=request.email,
        access_level=request.access_level,
        relationship_type=request.relationship_type,
        # Only keyed hashes are stored. The plain token and code exist in the
        # invitation email and nowhere else.
        token=encryption.hash_invitation_secret(token),
        code=encryption.hash_invitation_secret(code),
        code_expires_at=code_expires_at,
        token_expires_at=token_expires_at
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    
    # Send invitation email with link and code
    try:
        email_sent = email_service.send_collaborator_invitation(
            to_email=request.email,
            owner_name=current_user.name or "BeeWise User",
            owner_first_name=current_user.first_name,
            access_level=request.access_level,
            relationship_type=request.relationship_type,
            invitation_token=token,
            invitation_code=code
        )
        if email_sent:
            logger.info(f"Invitation email sent to {request.email}")
        else:
            logger.warning(f"Failed to send invitation email to {request.email}")
    except Exception as e:
        logger.error(f"Error sending invitation email: {e}")
        # Don't fail the request if email fails
    
    return {
        "id": invitation.id,
        "owner_id": invitation.owner_id,
        "collaborator_email": invitation.collaborator_email,
        "owner_email": current_user.email,
        "owner_name": current_user.name,
        "owner_first_name": current_user.first_name,
        "access_level": invitation.access_level,
        "relationship_type": invitation.relationship_type,
        "created_at": invitation.created_at,
        "expires_at": invitation.token_expires_at,
        "is_accepted": invitation.is_accepted
    }


@router.post("/accept", response_model=CollaboratorResponse)
def accept_invitation(
    request: AcceptInvitationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Accept a collaboration invitation using token or code."""
    invitation = None
    
    if request.code:
        # Find by code (valid 5 minutes)
        invitation = db.query(CollaborationInvitation).filter(
            CollaborationInvitation.code.in_(encryption.invitation_secret_hashes(request.code)),
            CollaborationInvitation.is_accepted == False,
            CollaborationInvitation.code_expires_at > datetime.utcnow()
        ).first()
        
        if not invitation:
            raise HTTPException(status_code=400, detail="Invalid or expired invitation code")
    
    elif request.token:
        # Find by token (valid 1 day)
        invitation = db.query(CollaborationInvitation).filter(
            CollaborationInvitation.token.in_(encryption.invitation_secret_hashes(request.token)),
            CollaborationInvitation.is_accepted == False,
            CollaborationInvitation.token_expires_at > datetime.utcnow()
        ).first()
        
        if not invitation:
            raise HTTPException(status_code=400, detail="Invalid or expired invitation token")
    
    else:
        raise HTTPException(status_code=400, detail="Either code or token must be provided")
    
    # Verify email matches
    if invitation.collaborator_email.lower() != current_user.email.lower():
        raise HTTPException(status_code=403, detail="This invitation is for a different email address")
    
    # Check if collaboration already exists
    existing = db.query(Collaborator).filter(
        Collaborator.owner_id == invitation.owner_id,
        Collaborator.collaborator_id == current_user.id,
        Collaborator.is_active == True
    ).first()
    
    if existing:
        # Mark invitation as accepted even though collaboration exists
        invitation.is_accepted = True
        invitation.accepted_at = datetime.utcnow()
        db.commit()
        raise HTTPException(status_code=400, detail="Collaboration already exists")
    
    # Create collaboration
    collaboration = Collaborator(
        owner_id=invitation.owner_id,
        collaborator_id=current_user.id,
        access_level=invitation.access_level,
        relationship_type=invitation.relationship_type
    )
    db.add(collaboration)
    
    # Mark invitation as accepted
    invitation.is_accepted = True
    invitation.accepted_at = datetime.utcnow()
    
    db.commit()
    db.refresh(collaboration)
    
    owner_user = db.query(User).filter(User.id == invitation.owner_id).first()
    
    return {
        "id": collaboration.id,
        "owner_id": collaboration.owner_id,
        "collaborator_id": collaboration.collaborator_id,
        "owner_email": owner_user.email,
        "owner_name": owner_user.name,
        "owner_first_name": owner_user.first_name,
        "collaborator_email": current_user.email,
        "collaborator_name": current_user.name,
        "collaborator_first_name": current_user.first_name,
        "access_level": collaboration.access_level,
        "relationship_type": collaboration.relationship_type,
        "created_at": collaboration.created_at,
        "is_active": collaboration.is_active
    }


@router.put("/{collaborator_id}/access-level", response_model=CollaboratorResponse)
def update_access_level(
    collaborator_id: UUID,
    request: UpdateAccessLevelRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update a collaborator's access level (only owner can update)."""
    collaboration = db.query(Collaborator).filter(
        Collaborator.id == collaborator_id,
        Collaborator.owner_id == current_user.id,
        Collaborator.is_active == True
    ).first()
    
    if not collaboration:
        raise HTTPException(status_code=404, detail="Collaboration not found")
    
    if request.access_level not in ['viewer', 'editor']:
        raise HTTPException(status_code=400, detail="access_level must be 'viewer' or 'editor'")
    
    collaboration.access_level = request.access_level
    db.commit()
    db.refresh(collaboration)
    
    collaborator_user = db.query(User).filter(User.id == collaboration.collaborator_id).first()
    
    return {
        "id": collaboration.id,
        "owner_id": collaboration.owner_id,
        "collaborator_id": collaboration.collaborator_id,
        "owner_email": current_user.email,
        "owner_name": current_user.name,
        "owner_first_name": current_user.first_name,
        "collaborator_email": collaborator_user.email,
        "collaborator_name": collaborator_user.name,
        "collaborator_first_name": collaborator_user.first_name,
        "access_level": collaboration.access_level,
        "relationship_type": collaboration.relationship_type,
        "created_at": collaboration.created_at,
        "is_active": collaboration.is_active
    }


@router.put("/{collaborator_id}/relationship-type", response_model=CollaboratorResponse)
def update_relationship_type(
    collaborator_id: UUID,
    request: UpdateRelationshipTypeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update a collaborator's relationship type (only owner can update)."""
    collaboration = db.query(Collaborator).filter(
        Collaborator.id == collaborator_id,
        Collaborator.owner_id == current_user.id,
        Collaborator.is_active == True
    ).first()
    
    if not collaboration:
        raise HTTPException(status_code=404, detail="Collaboration not found")
    
    # Validate relationship type if provided
    valid_relationship_types = ['Spouse/Partner', 'Child', 'Parent', 'Sibling', 'Financial Advisor']
    if request.relationship_type and request.relationship_type not in valid_relationship_types:
        raise HTTPException(
            status_code=400,
            detail=f"relationship_type must be one of: {', '.join(valid_relationship_types)}"
        )
    
    collaboration.relationship_type = request.relationship_type
    db.commit()
    db.refresh(collaboration)
    
    collaborator_user = db.query(User).filter(User.id == collaboration.collaborator_id).first()
    
    return {
        "id": collaboration.id,
        "owner_id": collaboration.owner_id,
        "collaborator_id": collaboration.collaborator_id,
        "owner_email": current_user.email,
        "owner_name": current_user.name,
        "owner_first_name": current_user.first_name,
        "collaborator_email": collaborator_user.email,
        "collaborator_name": collaborator_user.name,
        "collaborator_first_name": collaborator_user.first_name,
        "access_level": collaboration.access_level,
        "relationship_type": collaboration.relationship_type,
        "created_at": collaboration.created_at,
        "is_active": collaboration.is_active
    }


@router.delete("/{collaborator_id}")
def remove_collaborator(
    collaborator_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove a collaborator (soft delete - only owner can remove)."""
    collaboration = db.query(Collaborator).filter(
        Collaborator.id == collaborator_id,
        Collaborator.owner_id == current_user.id,
        Collaborator.is_active == True
    ).first()
    
    if not collaboration:
        raise HTTPException(status_code=404, detail="Collaboration not found")
    
    collaboration.is_active = False
    db.commit()
    
    return {"success": True, "message": "Collaborator removed"}


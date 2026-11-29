"""
GPS Tracking Service for mileage expenses
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app import db
from app.models import Expense
from app.models.expense_gps import MileageTrack

logger = logging.getLogger(__name__)


def haversine_distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two WGS84 points in meters."""
    from math import atan2, cos, radians, sin, sqrt

    earth_radius_m = 6371000.0
    lat1_r = radians(lat1)
    lon1_r = radians(lng1)
    lat2_r = radians(lat2)
    lon2_r = radians(lng2)
    dlat = lat2_r - lat1_r
    dlon = lon2_r - lon1_r
    a = sin(dlat / 2) ** 2 + cos(lat1_r) * cos(lat2_r) * sin(dlon / 2) ** 2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    return earth_radius_m * c


class GPSTrackingService:
    """Service for GPS tracking and mileage calculation"""

    def _load_owned_track(
        self, track_id: int, user_id: int, *, allow_admin: bool = False, is_admin: bool = False
    ) -> Tuple[Optional[MileageTrack], Optional[Dict[str, Any]]]:
        """Load a track that the caller owns (or admin). Returns (track, error_dict)."""
        track = MileageTrack.query.get(track_id)
        if not track:
            return None, {"success": False, "message": "Track not found", "status_code": 404}
        if track.user_id != user_id and not (allow_admin and is_admin):
            return None, {"success": False, "message": "Track not found", "status_code": 404}
        return track, None

    def start_tracking(
        self, user_id: int, latitude: float = None, longitude: float = None, location: str = None
    ) -> Dict[str, Any]:
        """Start GPS tracking for mileage"""
        track = MileageTrack(
            user_id=user_id, start_latitude=latitude, start_longitude=longitude, start_location=location, method="gps"
        )

        db.session.add(track)
        db.session.commit()

        return {"success": True, "track_id": track.id, "track": track.to_dict()}

    def add_track_point(
        self,
        track_id: int,
        latitude: float,
        longitude: float,
        timestamp: datetime = None,
        *,
        user_id: int,
        is_admin: bool = False,
    ) -> Dict[str, Any]:
        """Add a GPS point to the track"""
        track, err = self._load_owned_track(track_id, user_id, allow_admin=True, is_admin=is_admin)
        if err:
            return err

        if not track.track_points:
            track.track_points = []

        point = {"lat": latitude, "lng": longitude, "timestamp": (timestamp or datetime.utcnow()).isoformat()}

        track.track_points.append(point)
        track.updated_at = datetime.utcnow()

        db.session.commit()

        return {"success": True, "track": track.to_dict()}

    def stop_tracking(
        self,
        track_id: int,
        latitude: float = None,
        longitude: float = None,
        location: str = None,
        *,
        user_id: int,
        is_admin: bool = False,
    ) -> Dict[str, Any]:
        """Stop GPS tracking and calculate distance"""
        track, err = self._load_owned_track(track_id, user_id, allow_admin=True, is_admin=is_admin)
        if err:
            return err

        if track.ended_at:
            return {"success": False, "message": "Tracking already stopped"}

        track.end_latitude = latitude
        track.end_longitude = longitude
        track.end_location = location
        track.ended_at = datetime.utcnow()
        track.duration_seconds = int((track.ended_at - track.started_at).total_seconds())

        # Calculate distance
        if track.track_points and len(track.track_points) > 1:
            # Use track points for more accurate distance
            distance = track.calculate_distance_from_track_points()
        elif track.start_latitude and track.end_latitude:
            # Use start/end coordinates
            distance = track.calculate_distance()
        else:
            distance = None

        db.session.commit()

        return {
            "success": True,
            "track": track.to_dict(),
            "distance_km": float(distance) if distance else None,
            "distance_miles": float(track.distance_miles) if track.distance_miles else None,
        }

    def create_expense_from_track(
        self,
        track_id: int,
        project_id: int = None,
        rate_per_km: float = None,
        *,
        user_id: int,
        is_admin: bool = False,
    ) -> Dict[str, Any]:
        """Create expense from GPS track"""
        track, err = self._load_owned_track(track_id, user_id, allow_admin=True, is_admin=is_admin)
        if err:
            return err

        if not track.ended_at:
            return {"success": False, "message": "Tracking must be stopped before creating expense"}

        if not track.distance_km:
            return {"success": False, "message": "Distance not calculated"}

        # Calculate amount
        rate = rate_per_km or 0.5  # Default rate
        amount = float(track.distance_km) * rate

        # Create expense attributed to the track owner (verified caller owns or is admin)
        mileage_title = f"Mileage: {track.start_location or 'Start'} → {track.end_location or 'End'}"
        expense = Expense(
            user_id=track.user_id,
            project_id=project_id,
            title=mileage_title,
            expense_date=track.started_at.date(),
            amount=amount,
            category="travel",
            description=mileage_title,
            notes=f"GPS tracked: {track.distance_km}km ({track.distance_miles} miles)",
        )

        db.session.add(expense)
        db.session.flush()

        # Link track to expense
        track.expense_id = expense.id
        db.session.commit()

        return {"success": True, "expense": expense.to_dict(), "track": track.to_dict()}

    def calculate_route_distance(
        self, start_lat: float, start_lng: float, end_lat: float, end_lng: float
    ) -> Dict[str, Any]:
        """Calculate route distance between two points (can use routing API)"""
        # Simple Haversine calculation (straight line)
        # In production, use Google Maps API or similar for actual route distance
        distance_km = haversine_distance_m(start_lat, start_lng, end_lat, end_lng) / 1000.0
        distance_miles = distance_km * 0.621371

        return {
            "distance_km": round(distance_km, 2),
            "distance_miles": round(distance_miles, 2),
            "method": "haversine",  # Straight line, not actual route
        }

    def get_user_tracks(
        self, user_id: int, start_date: datetime = None, end_date: datetime = None, limit: int = 50
    ) -> List[Dict]:
        """Get GPS tracks for a user"""
        query = MileageTrack.query.filter_by(user_id=user_id)

        if start_date:
            query = query.filter(MileageTrack.started_at >= start_date)
        if end_date:
            query = query.filter(MileageTrack.started_at <= end_date)

        tracks = query.order_by(MileageTrack.started_at.desc()).limit(limit).all()

        return [t.to_dict() for t in tracks]

from flask import request, jsonify, current_app
from api.equipment_booking_api import EquipmentBooking
from models import db
from flask import Blueprint

booking_status_bp = Blueprint('booking_status_bp', __name__, url_prefix='/equipment_system')

@booking_status_bp.route('/api/booking_status', methods=['POST'])
def update_booking_status():
    try:
        data = request.get_json() or {}
        current_app.logger.debug(f"update_booking_status payload: {data}")
        booking_id = data.get('id')
        new_status = data.get('status')

        if not booking_id or new_status not in ['approved', 'rejected']:
            current_app.logger.warning(f"Invalid booking status payload: {data}")
            return jsonify({'error': 'Invalid request', 'payload': data}), 400

        # Try to coerce booking_id to integer if possible (DB id is Integer)
        booking = None
        try:
            bid_int = int(booking_id)
            booking = EquipmentBooking.query.filter_by(id=bid_int).first()
        except Exception:
            # If casting fails, also try string match (some setups store string ids)
            current_app.logger.debug(f"booking_id not int: {booking_id}, trying string match")
            booking = EquipmentBooking.query.filter_by(id=booking_id).first()

        if not booking:
            current_app.logger.warning(f"Booking not found for id={booking_id}")
            return jsonify({'error': 'Booking not found', 'id': booking_id}), 404

        booking.status = new_status.capitalize()
        db.session.commit()
        current_app.logger.info(f"Booking id={booking.id} status updated to {booking.status}")
        return jsonify({'success': True, 'status': booking.status})
    except Exception as e:
        import traceback as _tb
        tb = _tb.format_exc()
        current_app.logger.error(f"Error updating booking status: {e}\n{tb}")
        return jsonify({'error': 'Internal server error', 'message': str(e), 'trace': tb}), 500

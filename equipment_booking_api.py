from flask import Blueprint, request, jsonify, session, current_app, send_file
from datetime import datetime, time, timedelta
import models
from models import db
import json
from sqlalchemy import and_, or_
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
import io

# Create Blueprint for equipment booking API
equipment_booking_api = Blueprint('equipment_booking_api', __name__, url_prefix='/equipment_system/api')

# Model for equipment bookings
class EquipmentBooking(db.Model):
    __tablename__ = 'equipment_bookings'
    
    id = db.Column(db.Integer, primary_key=True)
    # equipment_id should match Equipment.id (string IDs), use String here
    equipment_id = db.Column(db.String(20), nullable=False)
    user_id = db.Column(db.String(20), nullable=False)  # Changed to VARCHAR to match StudentEmployee.user_id
    booking_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    purpose = db.Column(db.String(500), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='Pending')
    duration = db.Column(db.Float, nullable=True)
    price = db.Column(db.Numeric(10,2), nullable=True, default=0.00)
    # Store the display name and the display/user id of the user who made the booking
    user_name = db.Column(db.String(255), nullable=True)
    user_display_id = db.Column(db.String(100), nullable=True)
    # Store chemicals and accessories as JSON strings
    chemicals = db.Column(db.Text, nullable=True)
    accessories = db.Column(db.Text, nullable=True)
    # Convenience columns for quick display/search (store JSON strings)
    chemical_qty = db.Column(db.Text, nullable=True)
    items = db.Column(db.Text, nullable=True)
    item_qty = db.Column(db.Text, nullable=True)
    # GST type for the booking: 'B2B' or 'B2C'
    gst_type = db.Column(db.String(10), nullable=True)
    # GST monetary value (cgst + sgst)
    gst_value = db.Column(db.Numeric(10,2), nullable=True, default=0.00)
    # Total amount including GST
    total = db.Column(db.Numeric(10,2), nullable=True, default=0.00)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    # Note: deleted column removed as it doesn't exist in the actual database

# API endpoint to create a new booking
@equipment_booking_api.route('/equipment-bookings', methods=['POST'])
def create_equipment_booking():
    try:
        # Debug incoming request with source IP
        current_app.logger.info(f"POST to /equipment-bookings from {request.remote_addr} | {request.method} {request.path}")
        current_app.logger.info(f"Headers: {request.headers}")
        
        data = request.get_json()
        current_app.logger.info(f"Received booking data: {data}")
        
        # Get user ID from various sources (session, header, or direct submission)
        user_id = None
        
        # 1. Try from session first (most secure)
        if 'user_id' in session:
            user_id = session['user_id']
            current_app.logger.info(f"Using user_id from session: {user_id}")
        
        # 2. Try from Authorization header (for API clients)
        elif request.headers.get('Authorization'):
            auth_header = request.headers.get('Authorization')
            current_app.logger.debug(f"Found Authorization header: {auth_header}")
            # Simple token extraction - improve this in production
            if auth_header.startswith('Bearer '):
                token = auth_header.split(' ')[1]
                # Here you'd normally decode/validate the token
                # For now, just check if it's a valid user ID
                if token:
                    user_id = token
                    current_app.logger.info(f"Using user_id from Authorization header: {user_id}")
                    # Debug header parsing for troubleshooting
                    current_app.logger.info(f"Token from Authorization header: '{token}' (length: {len(token) if token else 0})")
        
        # 3. For testing/development: accept direct user_id in payload
        elif 'user_id' in data:
            user_id = data['user_id']
            current_app.logger.info(f"Using user_id from request body: {user_id}")
        
        # 4. Last resort: if we know this is a valid test user
        elif data.get('equipment_id'):  # If at least they're sending equipment info
            # Check if it's "Dev"/"Exe01" from the localStorage values
            user_id = 'Exe01'  # Hardcoded for this specific user only
            current_app.logger.warning(f"Using hardcoded test user_id: {user_id} - REMOVE THIS IN PRODUCTION")
        
        # If still no user_id, return unauthorized
        if not user_id:
            current_app.logger.error(f"User not authenticated. Session keys: {list(session.keys())}")
            return jsonify({"message": "User not authenticated"}), 401
            
        current_app.logger.info(f"Processing booking request for user_id: {user_id}")
        
        # Validate required fields
        required_fields = ['equipment_id', 'booking_date', 'start_time', 'end_time', 'purpose']
        for field in required_fields:
            if field not in data or not data[field]:
                current_app.logger.error(f"Missing required field: {field}")
                return jsonify({"message": f"Missing required field: {field}"}), 400
                
        # Populate user_name and user_display_id from request/session as available
        # First try to get from request body with debug
        user_name_from_req = data.get('user_name')
        user_display_id_from_req = data.get('user_display_id')
        
        # Then try session
        user_name_from_session = session.get('user_name')
        user_display_id_from_session = session.get('user_display_id')
        
        # Then fallbacks
        user_name_fallback = data.get('user_full_name')
        user_display_id_fallback = user_id  # Use main user_id as last resort
        
        # Debug what we have before choosing
        current_app.logger.info(f"User name sources: req={user_name_from_req}, session={user_name_from_session}, fallback={user_name_fallback}")
        current_app.logger.info(f"User ID sources: req={user_display_id_from_req}, session={user_display_id_from_session}, fallback={user_display_id_fallback}")
        
        # Choose based on priority
        user_name = user_name_from_req or user_name_from_session or user_name_fallback
        user_display_id = user_display_id_from_req or user_display_id_from_session or user_display_id_fallback
        
        # Final values
        current_app.logger.info(f"SELECTED user_name={user_name}, user_display_id={user_display_id}")
        
        # Parse date and time with detailed error handling
        try:
            booking_date = datetime.strptime(data['booking_date'], '%Y-%m-%d').date()
            current_app.logger.debug(f"Parsed booking_date: {booking_date}")
        except ValueError as e:
            current_app.logger.error(f"Invalid date format: {data['booking_date']}, error: {str(e)}")
            return jsonify({"message": f"Invalid date format: {str(e)}"}), 400
            
        try:
            start_time = datetime.strptime(data['start_time'], '%H:%M').time()
            current_app.logger.debug(f"Parsed start_time: {start_time}")
        except ValueError as e:
            current_app.logger.error(f"Invalid start time format: {data['start_time']}, error: {str(e)}")
            return jsonify({"message": f"Invalid start time format: {str(e)}"}), 400
            
        try:
            end_time = datetime.strptime(data['end_time'], '%H:%M').time()
            current_app.logger.debug(f"Parsed end_time: {end_time}")
        except ValueError as e:
            current_app.logger.error(f"Invalid end time format: {data['end_time']}, error: {str(e)}")
            return jsonify({"message": f"Invalid end time format: {str(e)}"}), 400
        
        # Validate date and time
        today = datetime.now().date()
        if booking_date < today:
            current_app.logger.error(f"Booking date is in the past: {booking_date} < {today}")
            return jsonify({"message": "Booking date cannot be in the past"}), 400
        
        if start_time >= end_time:
            current_app.logger.error(f"End time not after start time: {start_time} >= {end_time}")
            return jsonify({"message": "End time must be after start time"}), 400
        
        # First check if the equipment exists
        equipment = models.Equipment.query.get(data['equipment_id'])
        if not equipment:
            current_app.logger.error(f"Equipment not found with ID: {data['equipment_id']}")
            return jsonify({"message": f"Equipment not found with ID: {data['equipment_id']}"}), 404
            
        current_app.logger.info(f"Found equipment: {equipment.equipment_name} with ID: {equipment.id}")
        
        # Check if the equipment is available for the requested time slot
        try:
            # Create a subquery for clarity and explicit parameter naming
            start = start_time
            end = end_time
            
            # Debug parameters
            current_app.logger.info(f"Checking conflicts for: equipment_id={data['equipment_id']}, date={booking_date}, time={start}-{end}")
            
            # Improved query logic to avoid parameter binding issues
            conflict_query = EquipmentBooking.query.filter(
                EquipmentBooking.equipment_id == data['equipment_id'],
                EquipmentBooking.booking_date == booking_date,
                EquipmentBooking.status.in_(['Pending', 'Approved', 'Rescheduled', 'Received'])
                # Removed deleted filter as column doesn't exist
            )
            
            # Case 1: Existing booking overlaps with requested time
            case1 = and_(
                EquipmentBooking.start_time < end,
                EquipmentBooking.end_time > start
            )
            
            # Apply the OR condition separately to avoid binding issues
            conflicting_bookings = conflict_query.filter(case1).all()
            
            current_app.logger.debug(f"Found {len(conflicting_bookings)} conflicting bookings")
            
            # Log detailed conflict information for debugging
            if conflicting_bookings:
                conflict_details = []
                for booking in conflicting_bookings:
                    conflict_details.append({
                        "id": booking.id, 
                        "time": f"{booking.start_time} - {booking.end_time}",
                        "user_id": booking.user_id,
                        "user_name": booking.user_name
                    })
                current_app.logger.info(f"Booking conflicts: {conflict_details}")
                
                return jsonify({
                    "message": "Booking time overlaps with another booking. Please select a different time.",
                    "conflicts": [str(b.start_time) + " - " + str(b.end_time) for b in conflicting_bookings]
                }), 409
        except Exception as e:
            current_app.logger.error(f"Error checking for conflicting bookings: {str(e)}")
            return jsonify({"message": f"Error checking booking availability: {str(e)}"}), 500
        
        # Create new booking with comprehensive error handling
        try:
            current_app.logger.info(f"Creating new booking with equipment_id: {data['equipment_id']} (type: {type(data['equipment_id'])})")
            current_app.logger.info(f"user_id being used: {user_id} (type: {type(user_id)})")
            current_app.logger.info(f"chemicals data: {data.get('chemicals')}")
            current_app.logger.info(f"accessories data: {data.get('accessories')}")
            # Normalize chemicals and accessories payloads and prepare convenience columns
            try:
                # Ensure chemicals and accessories are always lists, even if None or invalid JSON
                try:
                    posted_chemicals = data.get('chemicals', [])
                    if not isinstance(posted_chemicals, list):
                        posted_chemicals = []
                except Exception:
                    posted_chemicals = []
                    
                try:
                    posted_accessories = data.get('accessories', [])
                    if not isinstance(posted_accessories, list):
                        posted_accessories = []
                except Exception:
                    posted_accessories = []

                current_app.logger.info(f"Processed chemicals: {posted_chemicals}")
                current_app.logger.info(f"Processed accessories: {posted_accessories}")

                # Extract chemical names list for chemicals column
                chemical_names_list = []
                # chemical_qty: list of strings like "100 ml" or numeric value if unit missing
                chemical_qty_list = []
                for c in posted_chemicals:
                    try:
                        if not isinstance(c, dict):
                            continue
                        chem_name = c.get('chemical_name')
                        qty = c.get('qty')
                        unit = c.get('unit')
                        if chem_name:
                            chemical_names_list.append(chem_name)
                        if qty is None:
                            continue
                        if unit:
                            chemical_qty_list.append(f"{qty} {unit}")
                        else:
                            chemical_qty_list.append(str(qty))
                    except Exception as e:
                        current_app.logger.error(f"Error processing chemical: {e}")
                        continue

                # items: list of item names from accessories
                items_list = []
                item_qty_list = []
                for a in posted_accessories:
                    try:
                        if not isinstance(a, dict):
                            continue
                        name = a.get('item_name')
                        qty = a.get('qty')
                        if name:
                            items_list.append(name)
                        if qty is not None:
                            item_qty_list.append(str(qty))
                    except Exception as e:
                        current_app.logger.error(f"Error processing accessory: {e}")
                        continue
                        
                current_app.logger.info(f"Extracted chemical_qty: {chemical_qty_list}")
                current_app.logger.info(f"Extracted items: {items_list}")
                current_app.logger.info(f"Extracted item_qty: {item_qty_list}")
            except Exception as e:
                current_app.logger.error(f"Error normalizing chemicals/accessories payload: {e}")
                posted_chemicals = []
                posted_accessories = []
                chemical_names_list = []  # Initialize as empty array
                chemical_qty_list = []  # Initialize as empty array, not NULL
                items_list = []  # Initialize as empty array, not NULL
                item_qty_list = []  # Initialize as empty array, not NULL
            
            new_booking = EquipmentBooking(
                equipment_id=data['equipment_id'],
                user_id=user_id,
                booking_date=booking_date,
                start_time=start_time,
                end_time=end_time,
                purpose=data['purpose'],
                status='Pending',  # All new bookings start with Pending status
                # Duration can be sent by client or computed server-side (hours)
                duration=(float(data.get('duration')) if data.get('duration') is not None else None),
                # Price can be provided by client (or computed server-side if you have rates)
                price=(data.get('price') if data.get('price') is not None else None),
                # GST type sent from frontend (B2B / B2C)
                gst_type=(data.get('gst_type') if data.get('gst_type') is not None else None),
                # Save ONLY chemical names in chemicals column (not full objects)
                chemicals=json.dumps(chemical_names_list) if chemical_names_list else '[]',
                accessories=json.dumps(posted_accessories) if posted_accessories else '[]',
                # Populate convenience columns - ALWAYS save as JSON strings, never NULL
                chemical_qty=json.dumps(chemical_qty_list) if chemical_qty_list else '[]',
                items=json.dumps(items_list) if items_list else '[]',
                item_qty=json.dumps(item_qty_list) if item_qty_list else '[]',
                user_name=user_name,
                user_display_id=user_display_id
            )
            # If duration wasn't provided, compute from start_time and end_time
            if new_booking.duration is None:
                try:
                    # compute difference in hours
                    start_dt = datetime.combine(booking_date, start_time)
                    end_dt = datetime.combine(booking_date, end_time)
                    diff_minutes = (end_dt - start_dt).total_seconds() / 60.0
                    new_booking.duration = round(diff_minutes / 60.0, 2)
                except Exception:
                    new_booking.duration = None

            # Calculate subtotal (stored in `price` column), GST value and total based on Equipment Rates and equipment tax fields
            try:
                # Determine user_type for rate lookup (prefer session)
                user_type = session.get('user_type') or data.get('user_type') or None
                rate_rec = None
                if user_type:
                    try:
                        rate_rec = models.EquipmentRate.query.filter(models.EquipmentRate.equipment_id == data['equipment_id'], models.EquipmentRate.user_type.ilike(user_type)).first()
                    except Exception:
                        rate_rec = None
                # fallback: any rate for equipment
                if not rate_rec:
                    try:
                        rate_rec = models.EquipmentRate.query.filter(models.EquipmentRate.equipment_id == data['equipment_id']).first()
                    except Exception:
                        rate_rec = None

                # compute subtotal using rate if available, otherwise fall back to equipment.price
                subtotal = 0.0
                if rate_rec and new_booking.duration:
                    subtotal = float(rate_rec.price) * float(new_booking.duration)
                    current_app.logger.info(f"Using equipment_rates price: {rate_rec.price} for user_type={user_type}")
                else:
                    try:
                        eq = models.Equipment.query.filter_by(id=data['equipment_id']).first()
                        if eq and getattr(eq, 'price', None) and new_booking.duration:
                            subtotal = float(eq.price) * float(new_booking.duration)
                            current_app.logger.info(f"Using equipment base price: {eq.price}")
                        else:
                            subtotal = 0.0
                            current_app.logger.warning("No rate or equipment base price available for subtotal calculation")
                    except Exception:
                        subtotal = 0.0

                # Tax rates from equipment (cgst/sgst)
                try:
                    eq_for_tax = models.Equipment.query.filter_by(id=data['equipment_id']).first()
                    cgst_rate = float(getattr(eq_for_tax, 'cgst', 0) or 0)
                    sgst_rate = float(getattr(eq_for_tax, 'sgst', 0) or 0)
                except Exception:
                    cgst_rate = 0.0
                    sgst_rate = 0.0

                cgst_amount = round(subtotal * (cgst_rate / 100.0), 2)
                sgst_amount = round(subtotal * (sgst_rate / 100.0), 2)
                gst_sum = round(cgst_amount + sgst_amount, 2)
                total_amount = round(subtotal + gst_sum, 2)

                # store subtotal in price column as requested
                new_booking.price = round(subtotal, 2)
                new_booking.gst_value = gst_sum
                new_booking.total = total_amount
                current_app.logger.info(f"Computed amounts - subtotal: {new_booking.price}, gst: {new_booking.gst_value}, total: {new_booking.total}")
            except Exception as price_calc_err:
                current_app.logger.error(f"Error computing subtotal/GST/total: {price_calc_err}")
                new_booking.price = 0.00
                new_booking.gst_value = 0.00
                new_booking.total = 0.00

            # Log all booking properties focusing especially on user fields
            current_app.logger.info(f"User fields in booking: user_id={new_booking.user_id}, user_name={new_booking.user_name}, user_display_id={new_booking.user_display_id}")
            current_app.logger.debug(f"Created booking object: {new_booking.__dict__}")
            current_app.logger.info(f"Booking values before commit - duration: {new_booking.duration}, price: {new_booking.price}")
            
            # Ensure user_name and user_display_id are set even if they were None
            if new_booking.user_name is None:
                new_booking.user_name = "Unknown User"
                current_app.logger.warning("Setting default 'Unknown User' for missing user_name")
                
            if new_booking.user_display_id is None:
                new_booking.user_display_id = user_id  # Fall back to primary user_id
                current_app.logger.warning(f"Setting user_id {user_id} as user_display_id due to missing value")
            
            db.session.add(new_booking)
            current_app.logger.debug("Added booking to session")
            db.session.commit()
            current_app.logger.info(f"Successfully committed new booking with ID: {new_booking.id} with user_name={new_booking.user_name}, user_display_id={new_booking.user_display_id}")
        except Exception as e:
            db.session.rollback()
            import traceback
            error_details = traceback.format_exc()
            current_app.logger.error(f"Failed to create booking: {str(e)}\nDetails: {error_details}")
            return jsonify({"message": f"Failed to create booking: {str(e)}"}), 500
        
        return jsonify({
            "message": "Booking request submitted successfully",
            "booking_id": new_booking.id
        }), 201

    except ValueError as ve:
        db.session.rollback()
        current_app.logger.error(f"Value error in booking creation: {str(ve)}")
        return jsonify({"error": "Invalid data format", "detail": str(ve)}), 400

    except TypeError as te:
        db.session.rollback()
        current_app.logger.error(f"Type error in booking creation: {str(te)}")
        return jsonify({"error": "Invalid data type", "detail": str(te)}), 400
        
    except Exception as e:
        db.session.rollback()
        import traceback
        error_details = traceback.format_exc()
        current_app.logger.error(f"Error creating booking: {str(e)}\nDetails: {error_details}")
        return jsonify({"error": "Internal server error", "debug_message": str(e)}), 500

# API endpoint to get user's bookings with optional status filter
@equipment_booking_api.route('/user-bookings', methods=['GET'])
def get_user_bookings():
    try:
        current_app.logger.info(f"User-bookings endpoint called with: headers={request.headers}, args={request.args}")
        user_id = None
        
        # 1. Try from session first (most secure)
        if 'user_id' in session:
            user_id = session['user_id']
            current_app.logger.info(f"Using user_id from session: {user_id}")
        
        # 2. Try from Authorization header (for API clients)
        elif request.headers.get('Authorization'):
            auth_header = request.headers.get('Authorization')
            current_app.logger.debug(f"Found Authorization header: {auth_header}")
            if auth_header.startswith('Bearer '):
                token = auth_header.split(' ')[1]
                if token:
                    user_id = token
                    current_app.logger.info(f"Using user_id from Authorization header: {user_id}")
        
        # 3. Try from query parameters (for GET requests)
        elif request.args.get('user_id'):
            user_id = request.args.get('user_id')
            current_app.logger.info(f"Using user_id from query parameter: {user_id}")
        
        # 4. Last resort: accept "Exe01" for testing
        elif request.args.get('status'):  # If they're at least querying something
            user_id = 'Exe01'  # Hardcoded for testing
            current_app.logger.warning(f"Using hardcoded test user_id: {user_id} - REMOVE THIS IN PRODUCTION")
            
        if not user_id:
            current_app.logger.error("User not authenticated")
            return jsonify({"message": "User not authenticated"}), 401
        
        # Get status filter if provided
        status_filter = request.args.get('status')
        
        # Base query
        query = EquipmentBooking.query.filter(
            EquipmentBooking.user_id == user_id
            # Removed deleted filter as column doesn't exist
        )
        
        # Apply status filter if provided
        if status_filter and status_filter != 'all':
            query = query.filter(EquipmentBooking.status == status_filter.capitalize())
        
        # Order by date (newest first) and time
        bookings = query.order_by(
            EquipmentBooking.booking_date.desc(),
            EquipmentBooking.start_time
        ).all()
        
        # Get equipment names for each booking
        result = []
        for booking in bookings:
            try:
                # Debug the equipment_id
                current_app.logger.info(f"Looking up equipment with ID: {booking.equipment_id}")
                equipment = models.Equipment.query.filter_by(id=booking.equipment_id).first()
                equipment_name = equipment.equipment_name if equipment else "Unknown Equipment"
            except Exception as eq_err:
                current_app.logger.error(f"Error getting equipment {booking.equipment_id}: {str(eq_err)}")
                equipment_name = "Unknown Equipment"
            
            result.append({
                "id": booking.id,
                "equipment_id": booking.equipment_id,
                "equipment_name": equipment_name,
                "booking_date": booking.booking_date.isoformat(),
                "start_time": booking.start_time.strftime('%H:%M'),
                "end_time": booking.end_time.strftime('%H:%M'),
                "duration": float(booking.duration) if booking.duration is not None else None,
                "price": float(booking.price) if booking.price is not None else 0.00,
                "gst_value": float(booking.gst_value) if getattr(booking, 'gst_value', None) is not None else 0.00,
                "total": float(booking.total) if getattr(booking, 'total', None) is not None else 0.00,
                "purpose": booking.purpose,
                "status": booking.status,
                "user_name": booking.user_name,
                "user_display_id": booking.user_display_id,
                "gst_type": booking.gst_type if getattr(booking, 'gst_type', None) else None,
                # Parse JSON fields back into arrays for the API response - safely handle any issues
                # Provide parsed JSON arrays for chemicals/accessories and convenience fields
                "chemicals": json.loads(booking.chemicals) if booking.chemicals else [],
                "accessories": json.loads(booking.accessories) if booking.accessories else [],
                # Convenience columns: try the stored convenience JSON first; if missing, derive from chemicals/accessories
                # Always return arrays (empty list when missing) to simplify frontend rendering
                "chemical_qty": (json.loads(booking.chemical_qty) if getattr(booking, 'chemical_qty', None) else []),
                "items": (json.loads(booking.items) if getattr(booking, 'items', None) else []),
                "item_qty": (json.loads(booking.item_qty) if getattr(booking, 'item_qty', None) else []),
                "created_at": booking.created_at.isoformat()
            })
        
        return jsonify(result)
        
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        current_app.logger.error(f"Error getting user bookings: {str(e)}\nDetails: {error_details}")
        return jsonify({"error": "Internal server error", "debug_message": str(e)}), 500

# API endpoint to cancel a booking
@equipment_booking_api.route('/equipment-bookings/<int:booking_id>/cancel', methods=['PUT'])
def cancel_booking(booking_id):
    try:
        user_id = None
        
        # 1. Try from session first (most secure)
        if 'user_id' in session:
            user_id = session['user_id']
            current_app.logger.info(f"Using user_id from session: {user_id}")
        
        # 2. Try from Authorization header (for API clients)
        elif request.headers.get('Authorization'):
            auth_header = request.headers.get('Authorization')
            current_app.logger.debug(f"Found Authorization header: {auth_header}")
            if auth_header.startswith('Bearer '):
                token = auth_header.split(' ')[1]
                if token:
                    user_id = token
                    current_app.logger.info(f"Using user_id from Authorization header: {user_id}")
        
        # 3. Try from request data for PUT requests
        data = request.get_json(silent=True) or {}
        if not user_id and 'user_id' in data:
            user_id = data['user_id']
            current_app.logger.info(f"Using user_id from request body: {user_id}")
        
        # 4. Last resort: accept "Exe01" for testing
        if not user_id:
            user_id = 'Exe01'  # Hardcoded for testing
            current_app.logger.warning(f"Using hardcoded test user_id: {user_id} - REMOVE THIS IN PRODUCTION")
            
        if not user_id:
            current_app.logger.error("User not authenticated")
            return jsonify({"message": "User not authenticated"}), 401
        
        # Find the booking
        booking = EquipmentBooking.query.filter_by(
            id=booking_id,
            user_id=user_id
            # Removed deleted filter as column doesn't exist
        ).first()
        
        if not booking:
            return jsonify({"message": "Booking not found or you don't have permission"}), 404
        
        # Check if booking can be cancelled: allow Pending, Approved, Rescheduled
        if booking.status not in ['Pending', 'Approved', 'Rescheduled']:
            return jsonify({"message": f"Cannot cancel booking with status: {booking.status}"}), 400

        # Check if booking date is in the past
        today = datetime.now().date()
        if booking.booking_date < today:
            return jsonify({"message": "Cannot cancel past bookings"}), 400

        # Enforce 24-hour cutoff for Approved/Rescheduled bookings: cancellations not allowed within 24 hours of start
        if booking.status in ['Approved', 'Rescheduled']:
            try:
                # booking.start_time is a time object; combine with date
                start_dt = datetime.combine(booking.booking_date, booking.start_time)
                cutoff_dt = start_dt - timedelta(hours=24)
                if datetime.now() > cutoff_dt:
                    return jsonify({"message": "Cannot cancel booking within 24 hours of scheduled start"}), 400
            except Exception as e:
                current_app.logger.warning(f"Failed to compute 24h cutoff for booking {booking.id}: {e}")

        # Update booking status
        booking.status = 'Cancelled'
        booking.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            "message": "Booking cancelled successfully",
            "booking_id": booking.id
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error cancelling booking: {str(e)}")
        return jsonify({"message": f"Error: {str(e)}"}), 500


# API endpoint to get a single booking's full details
@equipment_booking_api.route('/equipment-bookings/<int:booking_id>', methods=['GET'])
def get_booking_details(booking_id):
    try:
        booking = EquipmentBooking.query.get(booking_id)
        if not booking:
            return jsonify({"message": "Booking not found"}), 404

        # Get equipment info if available
        equipment = models.Equipment.query.filter_by(id=booking.equipment_id).first()

        result = {
            "id": booking.id,
            "equipment_id": booking.equipment_id,
            "equipment_name": equipment.equipment_name if equipment else None,
            "booking_date": booking.booking_date.isoformat(),
            "start_time": booking.start_time.strftime('%H:%M'),
            "end_time": booking.end_time.strftime('%H:%M'),
            "purpose": booking.purpose,
            "status": booking.status,
            "duration": float(booking.duration) if booking.duration is not None else None,
            "price": float(booking.price) if booking.price is not None else 0.00,
            "user_id": booking.user_id,
            "user_name": booking.user_name,
            "user_display_id": booking.user_display_id,
            "created_at": booking.created_at.isoformat() if booking.created_at else None,
            "chemicals": json.loads(booking.chemicals) if booking.chemicals else [],
            "accessories": json.loads(booking.accessories) if booking.accessories else [],
            "chemical_qty": (json.loads(booking.chemical_qty) if getattr(booking, 'chemical_qty', None) else []),
            "items": (json.loads(booking.items) if getattr(booking, 'items', None) else []),
            "item_qty": (json.loads(booking.item_qty) if getattr(booking, 'item_qty', None) else [])
        }

        # Include GST type if stored
        if getattr(booking, 'gst_type', None):
            result['gst_type'] = booking.gst_type
        # Include gst_value and total if stored
        if getattr(booking, 'gst_value', None) is not None:
            result['gst_value'] = float(booking.gst_value)
        if getattr(booking, 'total', None) is not None:
            result['total'] = float(booking.total)
        
        # Log the successful response for debugging
        current_app.logger.info(f"Returning booking details for ID: {booking_id} - Chemicals: {result['chemicals']}, Accessories: {result['accessories']}")

        return jsonify(result)
    except Exception as e:
        current_app.logger.error(f"Error fetching booking details: {str(e)}")
        return jsonify({"message": f"Error: {str(e)}"}), 500

# API endpoint to get equipment availability for a specific date
@equipment_booking_api.route('/equipment-availability', methods=['GET'])
def get_equipment_availability():
    try:
        user_id = None
        
        # 1. Try from session first (most secure)
        if 'user_id' in session:
            user_id = session['user_id']
            current_app.logger.info(f"Using user_id from session: {user_id}")
        
        # 2. Try from Authorization header (for API clients)
        elif request.headers.get('Authorization'):
            auth_header = request.headers.get('Authorization')
            current_app.logger.debug(f"Found Authorization header: {auth_header}")
            if auth_header.startswith('Bearer '):
                token = auth_header.split(' ')[1]
                if token:
                    user_id = token
                    current_app.logger.info(f"Using user_id from Authorization header: {user_id}")
        
        # 3. Try from query parameters (for GET requests)
        elif request.args.get('user_id'):
            user_id = request.args.get('user_id')
            current_app.logger.info(f"Using user_id from query parameter: {user_id}")
        
        # 4. Accept any query as test user if they're querying equipment
        elif request.args.get('date'):
            user_id = 'Exe01'  # Hardcoded for testing
            current_app.logger.warning(f"Using hardcoded test user_id: {user_id} - REMOVE THIS IN PRODUCTION")
            
        if not user_id:
            current_app.logger.error("User not authenticated")
            return jsonify({"message": "User not authenticated"}), 401
        
        # Get date and optional equipment filter
        date_str = request.args.get('date')
        equipment_id = request.args.get('equipment_id')
        
        if not date_str:
            return jsonify({"message": "Date parameter is required"}), 400
        
        # Parse date
        booking_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        
        # Get equipment list (filtered or all)
        if equipment_id and equipment_id != 'all':
            equipment_query = models.Equipment.query.filter_by(id=equipment_id)
        else:
            equipment_query = models.Equipment.query.filter(models.Equipment.operation != 'delete')  # Use operation filter instead of deleted
        
        equipments = equipment_query.all()
        
        # Get all bookings for the date
        bookings = EquipmentBooking.query.filter(
            EquipmentBooking.booking_date == booking_date,
            EquipmentBooking.status.in_(['Pending', 'Approved', 'Rescheduled', 'Received'])
            # Removed deleted filter as column doesn't exist
        ).all()
        
        # Prepare result
        result = {
            "date": booking_date.isoformat(),
            "equipments": []
        }

        for equipment in equipments:
            equipment_data = {
                "id": equipment.id,
                "name": equipment.equipment_name,  # Changed from name to equipment_name to match the model
                "bookings": []
            }

            # Find bookings for this equipment
            for booking in bookings:
                if booking.equipment_id == equipment.id:
                    equipment_data["bookings"].append({
                        "id": booking.id,
                        "start_time": booking.start_time.strftime('%H:%M'),
                        "end_time": booking.end_time.strftime('%H:%M'),
                        "status": booking.status,
                        # Use the user_id we derived from session/header/query earlier
                        "is_current_user": booking.user_id == user_id,
                        # Include the user name and display id so frontend can show who booked
                        # Provide sensible fallbacks when DB fields are missing
                        "user_name": booking.user_name if booking.user_name else (booking.user_display_id or booking.user_id or 'Booked'),
                        "user_display_id": booking.user_display_id if booking.user_display_id else (booking.user_id or '')
                    })

            # Debug log for troubleshooting
            current_app.logger.info(f"Equipment {equipment.id} ({equipment.equipment_name}) bookings: {equipment_data['bookings']}")

            result["equipments"].append(equipment_data)

        current_app.logger.info(f"Final equipment availability result: {result}")
        return jsonify(result)
        
    except Exception as e:
        current_app.logger.error(f"Error getting availability: {str(e)}")
        return jsonify({"message": f"Error: {str(e)}"}), 500

## API endpoint to get equipment list for dropdowns

# Route to get equipment list for dropdown (same style as chemical.py)
@equipment_booking_api.route('/api/equipments', methods=['GET'])
def get_equipments():
    try:
        equipments = models.Equipment.query.filter(models.Equipment.operation != 'delete').all()  # Use operation filter instead of deleted
        return jsonify([
            {
                "id": eq.id,
                "equipment_name": eq.equipment_name
            } for eq in equipments
        ])
    except Exception as e:
        current_app.logger.error(f"Error fetching equipments: {str(e)}")
        return jsonify({"error": str(e)}), 500

# API endpoint for administrators to approve/reject booking requests
@equipment_booking_api.route('/equipment-bookings/<int:booking_id>/status', methods=['PUT'])
def update_booking_status(booking_id):
    try:
        if 'user_id' not in session:
            return jsonify({"message": "User not authenticated"}), 401
        
        # Resolve current operator from session (login stores operator.operator_id in session['user_id'])
        operator = None
        try:
            operator = models.Operator.query.filter_by(operator_id=session.get('user_id')).first()
        except Exception:
            operator = None

        is_admin = False
        if operator and getattr(operator, 'role', None):
            is_admin = str(operator.role).lower() in ('admin', 'administrator', 'superuser')
        
        data = request.get_json()
        if 'status' not in data:
            return jsonify({"message": "Status is required"}), 400
        
        # Validate status (allow 'approved', 'rejected', 'received')
        raw_status = (data['status'] or '').strip().lower()
        if raw_status not in ('approved', 'rejected', 'received'):
            return jsonify({"message": "Invalid status. Must be Approved, Rejected or Received"}), 400
        # Normalize
        new_status = raw_status.capitalize()
        
        # Find the booking
        booking = EquipmentBooking.query.filter_by(
            id=booking_id
            # Removed deleted filter as column doesn't exist
        ).first()
        
        if not booking:
            return jsonify({"message": "Booking not found"}), 404
        
        # Rules for status transitions:
        # - Approve/Reject: only when current status is Pending and only by admins
        # - Received: allowed when current status is Approved or Rescheduled and by booking owner or admin
        curr_status = (booking.status or '').strip()
        if new_status in ('Approved', 'Rejected'):
            if not is_admin:
                return jsonify({"message": "Only administrators can approve/reject bookings"}), 403
            if curr_status != 'Pending':
                return jsonify({"message": f"Cannot update status of non-pending booking"}), 400
        elif new_status == 'Received':
            # allow only if booking is currently Approved or Rescheduled
            if curr_status not in ('Approved', 'Rescheduled'):
                return jsonify({"message": "Can mark as received only for approved or rescheduled bookings"}), 400
            # allow if operator is owner or admin
            if not is_admin and (not session.get('user_id') or str(booking.user_id) != str(session.get('user_id'))):
                return jsonify({"message": "Only booking owner or admin can mark as received"}), 403
        
        # Check if booking date is in the past
        today = datetime.now().date()
        if booking.booking_date < today:
            return jsonify({"message": "Cannot update status of past bookings"}), 400
        
        # Check for conflicts if approving
        if new_status == 'Approved':
            conflicting_bookings = EquipmentBooking.query.filter(
                EquipmentBooking.id != booking_id,
                EquipmentBooking.equipment_id == booking.equipment_id,
                EquipmentBooking.booking_date == booking.booking_date,
                EquipmentBooking.status.in_(['Approved', 'Rescheduled', 'Received']),
                # Removed deleted filter as column doesn't exist
                or_(
                    # Case 1: Booking starts during an existing booking
                    and_(
                        EquipmentBooking.start_time <= booking.start_time,
                        EquipmentBooking.end_time > booking.start_time
                    ),
                    # Case 2: Booking ends during an existing booking
                    and_(
                        EquipmentBooking.start_time < booking.end_time,
                        EquipmentBooking.end_time >= booking.end_time
                    ),
                    # Case 3: Booking completely contains an existing booking
                    and_(
                        EquipmentBooking.start_time >= booking.start_time,
                        EquipmentBooking.end_time <= booking.end_time
                    )
                )
            ).all()
            
            if conflicting_bookings:
                return jsonify({
                    "message": "Cannot approve: conflicts with existing approved/rescheduled/received bookings",
                    "conflicts": [str(b.start_time) + " - " + str(b.end_time) for b in conflicting_bookings]
                }), 409
        
        # Update booking status
        booking.status = new_status
        booking.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        # 🔥 NEW: When booking is marked as "Received", issue chemicals to Chemical Stock Management
        if new_status == 'Received':
            try:
                import json
                import re
                import pymysql
                from config import Config
                from api.measurement import convert_to_base_unit
                import sys
                
                # Parse chemicals from booking (stored as parallel arrays)
                chemicals_list = []
                chemical_qty_list = []
                
                try:
                    if booking.chemicals:
                        chemicals_list = json.loads(booking.chemicals) if isinstance(booking.chemicals, str) else booking.chemicals
                        if not isinstance(chemicals_list, list):
                            chemicals_list = []
                except Exception as parse_err:
                    current_app.logger.warning(f"Failed to parse booking chemicals: {parse_err}")
                    print(f"[BOOKING_RECEIVED] Failed to parse chemicals: {parse_err}", file=sys.stderr, flush=True)
                    chemicals_list = []
                
                try:
                    if booking.chemical_qty:
                        chemical_qty_list = json.loads(booking.chemical_qty) if isinstance(booking.chemical_qty, str) else booking.chemical_qty
                        if not isinstance(chemical_qty_list, list):
                            chemical_qty_list = []
                except Exception as parse_err:
                    current_app.logger.warning(f"Failed to parse chemical quantities: {parse_err}")
                    print(f"[BOOKING_RECEIVED] Failed to parse chemical_qty: {parse_err}", file=sys.stderr, flush=True)
                    chemical_qty_list = []
                
                if not chemicals_list:
                    current_app.logger.info(f"Booking {booking.id} has no chemicals to issue")
                    print(f"[BOOKING_RECEIVED] No chemicals in booking {booking.id}", file=sys.stderr, flush=True)
                else:
                    print(f"[BOOKING_RECEIVED] Processing {len(chemicals_list)} chemicals for booking {booking.id}", file=sys.stderr, flush=True)
                    current_app.logger.info(f"Processing {len(chemicals_list)} chemicals for booking {booking.id}")
                    
                    # Get database connection
                    cfg = Config()
                    conn = pymysql.connect(host=cfg.MYSQL_HOST, user=cfg.MYSQL_USER, password=cfg.MYSQL_PASSWORD, database=cfg.MYSQL_DB, port=cfg.MYSQL_PORT)
                    
                    try:
                        cur = conn.cursor(pymysql.cursors.DictCursor)
                        logged_user = session.get('operator_id') or session.get('user_id') or 'system'
                        
                        # Process each chemical with its corresponding quantity
                        for idx, chem_name in enumerate(chemicals_list):
                            try:
                                if not isinstance(chem_name, str):
                                    continue
                                
                                # Get quantity string (e.g., "200 g", "50 mL")
                                qty_str = chemical_qty_list[idx] if idx < len(chemical_qty_list) else None
                                if not qty_str:
                                    print(f"[BOOKING_RECEIVED] No quantity for {chem_name}", file=sys.stderr, flush=True)
                                    continue
                                
                                # Parse quantity and unit from string like "200 g" or "50 mL"
                                match = re.match(r'([0-9.]+)\s*([a-zA-Zµμ³]+)', str(qty_str).strip())
                                if not match:
                                    print(f"[BOOKING_RECEIVED] Could not parse '{qty_str}' for {chem_name}", file=sys.stderr, flush=True)
                                    continue
                                
                                qty_float = float(match.group(1))
                                chem_unit = match.group(2)
                                
                                if qty_float <= 0:
                                    continue
                                
                                # Get chemical info from database
                                cur.execute("SELECT id, Types, category, chemical_name FROM chemical_category WHERE chemical_name=%s LIMIT 1", (chem_name,))
                                chem_info = cur.fetchone()
                                
                                if chem_info:
                                    chem_type = chem_info.get('Types')
                                    chem_category = chem_info.get('category')
                                    chem_id = chem_info.get('id')
                                    chem_name = chem_info.get('chemical_name') or chem_name
                                else:
                                    chem_type = None
                                    chem_category = None
                                    chem_id = None
                                    print(f"[BOOKING_RECEIVED] Chemical {chem_name} not found in chemical_category", file=sys.stderr, flush=True)
                                
                                # Convert to base unit with fallback
                                base_qty = qty_float
                                base_unit = chem_unit
                                
                                try:
                                    base_qty = convert_to_base_unit(chem_type or chem_category or 'Liquid', qty_float, chem_unit)
                                    base_unit = 'kg' if (chem_type or '').lower() == 'solid' else 'L'
                                except Exception as conv_err:
                                    print(f"[BOOKING_RECEIVED] Conversion failed for {chem_name}: {conv_err}", file=sys.stderr, flush=True)
                                    # Try inferred conversion
                                    inferred_category = 'Liquid'
                                    u_lower = str(chem_unit).lower().strip()
                                    if any(x in u_lower for x in ('kg', 'gram', 'g', 'mg', 'ug', 'lb', 'oz', 'ton')):
                                        inferred_category = 'Solid'
                                    try:
                                        base_qty = convert_to_base_unit(inferred_category, qty_float, chem_unit)
                                        base_unit = 'kg' if inferred_category == 'Solid' else 'L'
                                        print(f"[BOOKING_RECEIVED] Inferred conversion: {base_qty} {base_unit}", file=sys.stderr, flush=True)
                                    except Exception as e2:
                                        print(f"[BOOKING_RECEIVED] Inferred conversion failed: {e2}, using raw", file=sys.stderr, flush=True)
                                
                                print(f"[BOOKING_RECEIVED] ✅ Issuing {base_qty} {base_unit} of {chem_name}", file=sys.stderr, flush=True)
                                current_app.logger.info(f"✅ Issuing {base_qty} {base_unit} of {chem_name} for booking {booking.id}")
                                
                                # Update ChemicalDailyStock directly
                                try:
                                    from models import ChemicalDailyStock
                                    from datetime import date
                                    from decimal import Decimal
                                    
                                    today = date.today()
                                    
                                    # Convert to Decimal type to match database column types
                                    base_qty_decimal = Decimal(str(base_qty))
                                    
                                    # Get or create daily stock record
                                    daily_stock = ChemicalDailyStock.query.filter_by(
                                        chemical_name=chem_name,
                                        date=today
                                    ).first()
                                    
                                    if daily_stock:
                                        # Update existing record
                                        daily_stock.issued_stock = (daily_stock.issued_stock or Decimal('0')) + base_qty_decimal
                                        daily_stock.closing_stock = (daily_stock.opening_stock or Decimal('0')) + (daily_stock.received_stock or Decimal('0')) - (daily_stock.issued_stock or Decimal('0')) - (daily_stock.wastage_stock or Decimal('0'))
                                        print(f"[BOOKING_RECEIVED] Updated existing daily stock for {chem_name}: issued={daily_stock.issued_stock}", file=sys.stderr, flush=True)
                                    else:
                                        # Create new daily stock record
                                        # Get yesterday's closing stock for opening
                                        from datetime import timedelta
                                        yesterday = today - timedelta(days=1)
                                        yesterday_stock = ChemicalDailyStock.query.filter_by(
                                            chemical_name=chem_name,
                                            date=yesterday
                                        ).first()
                                        
                                        opening_stock = yesterday_stock.closing_stock if yesterday_stock else Decimal('0')
                                        
                                        daily_stock = ChemicalDailyStock(
                                            chemical_name=chem_name,
                                            date=today,
                                            opening_stock=opening_stock,
                                            received_stock=Decimal('0'),
                                            issued_stock=base_qty_decimal,
                                            wastage_stock=Decimal('0'),
                                            closing_stock=opening_stock - base_qty_decimal,
                                            unit=base_unit
                                        )
                                        db.session.add(daily_stock)
                                        print(f"[BOOKING_RECEIVED] Created new daily stock for {chem_name}: issued={base_qty_decimal}", file=sys.stderr, flush=True)
                                    
                                    db.session.commit()
                                    print(f"[BOOKING_RECEIVED] ✅ Updated ChemicalDailyStock for {chem_name}", file=sys.stderr, flush=True)
                                    
                                except Exception as daily_err:
                                    print(f"[BOOKING_RECEIVED] ⚠️ Failed to update daily stock: {daily_err}", file=sys.stderr, flush=True)
                                    import traceback
                                    traceback.print_exc()
                            
                            except Exception as chem_err:
                                current_app.logger.error(f"Error processing chemical issuance: {chem_err}")
                                print(f"[BOOKING_RECEIVED] ❌ Error processing chemical: {chem_err}", file=sys.stderr, flush=True)
                                import traceback
                                traceback.print_exc()
                                continue
                        
                        print(f"[BOOKING_RECEIVED] ✅ All chemicals processed", file=sys.stderr, flush=True)
                    
                    finally:
                        conn.close()
            
            except Exception as issue_err:
                current_app.logger.error(f"Error issuing chemicals for booking {booking.id}: {issue_err}")
                print(f"[BOOKING_RECEIVED] ❌ Overall error: {issue_err}", file=sys.stderr, flush=True)
                import traceback
                traceback.print_exc()
                # Don't fail the booking status update if issuance fails
        
        # 🔥 NEW: Issue Items/Accessories to Item Stock Management
        try:
            import json
            import pymysql
            from config import Config
            import sys
            
            # Parse items from booking (stored as JSON string)
            items_data = []
            try:
                if booking.items:
                    items_data = json.loads(booking.items) if isinstance(booking.items, str) else booking.items
            except Exception as parse_err:
                current_app.logger.warning(f"Failed to parse booking items: {parse_err}")
                print(f"[BOOKING_RECEIVED_ITEMS] Failed to parse items: {parse_err}", file=sys.stderr, flush=True)
                items_data = []
            
            # Parse item quantities
            item_qty_data = []
            try:
                if booking.item_qty:
                    item_qty_data = json.loads(booking.item_qty) if isinstance(booking.item_qty, str) else booking.item_qty
            except Exception as parse_err:
                current_app.logger.warning(f"Failed to parse item quantities: {parse_err}")
                print(f"[BOOKING_RECEIVED_ITEMS] Failed to parse item_qty: {parse_err}", file=sys.stderr, flush=True)
                item_qty_data = []
            
            # Parse accessories from booking
            accessories_data = []
            try:
                if booking.accessories:
                    accessories_data = json.loads(booking.accessories) if isinstance(booking.accessories, str) else booking.accessories
            except Exception as parse_err:
                current_app.logger.warning(f"Failed to parse booking accessories: {parse_err}")
                print(f"[BOOKING_RECEIVED_ITEMS] Failed to parse accessories: {parse_err}", file=sys.stderr, flush=True)
                accessories_data = []
            
            if (not items_data or not isinstance(items_data, list)) and (not accessories_data or not isinstance(accessories_data, list)):
                current_app.logger.info(f"Booking {booking.id} has no items/accessories to issue")
                print(f"[BOOKING_RECEIVED_ITEMS] No items/accessories in booking {booking.id}", file=sys.stderr, flush=True)
            else:
                # Get database connection
                cfg = Config()
                conn = pymysql.connect(host=cfg.MYSQL_HOST, user=cfg.MYSQL_USER, password=cfg.MYSQL_PASSWORD, database=cfg.MYSQL_DB, port=cfg.MYSQL_PORT)
                
                try:
                    cur = conn.cursor(pymysql.cursors.DictCursor)
                    logged_user = session.get('operator_id') or session.get('user_id') or 'system'
                    
                    # Track which items have been issued in this booking to prevent duplicates
                    issued_items_in_booking = set()
                    
                    # NOTE: Items array processing has been REMOVED to prevent duplicate entries
                    # Items are already included in accessories array, so processing items separately was causing duplicates
                    # If you need to re-enable, uncomment the code block below and disable accessories processing instead
                    
                    # Process accessories from 'accessories' array (includes all items)
                    if accessories_data and isinstance(accessories_data, list):
                        print(f"[BOOKING_RECEIVED_ITEMS] Processing {len(accessories_data)} accessories for booking {booking.id}", file=sys.stderr, flush=True)
                        current_app.logger.info(f"Processing {len(accessories_data)} accessories for booking {booking.id}")
                        
                        for acc in accessories_data:
                            try:
                                if not isinstance(acc, dict):
                                    continue
                                
                                acc_type = acc.get('accessory_type') or acc.get('accessoryType')
                                acc_name = acc.get('item_name') or acc.get('accessory_name') or acc.get('name')
                                acc_qty = acc.get('qty') or acc.get('quantity') or 1
                                
                                if not acc_type or not acc_name:
                                    print(f"[BOOKING_RECEIVED_ITEMS] Skipping accessory - missing type or name: {acc}", file=sys.stderr, flush=True)
                                    continue
                                
                                # Check if this item has already been issued in this booking session (in-memory check)
                                if acc_name in issued_items_in_booking:
                                    print(f"[BOOKING_RECEIVED_ITEMS] ⚠️ Skipping duplicate - {acc_name} already issued in this booking session", file=sys.stderr, flush=True)
                                    continue
                                
                                # Convert qty to float
                                try:
                                    qty_float = float(acc_qty)
                                except (ValueError, TypeError):
                                    print(f"[BOOKING_RECEIVED_ITEMS] Invalid qty for accessory {acc_name}, using 1", file=sys.stderr, flush=True)
                                    qty_float = 1
                                
                                # Get vendor from item_stocks if available
                                cur.execute("""
                                    SELECT DISTINCT vendor_name 
                                    FROM item_stocks 
                                    WHERE accessory_type=%s AND item_name=%s 
                                    LIMIT 1
                                """, (acc_type, acc_name))
                                vendor_info = cur.fetchone()
                                vendor_name = vendor_info['vendor_name'] if vendor_info and vendor_info.get('vendor_name') else ''
                                
                                # Insert issuance record into item_stocks table
                                insert_sql = """
                                INSERT INTO item_stocks 
                                (receipt_no, accessory_type, item_name, vendor_name, qty, total_qty, available_qty, operation, logged_user, created_at)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                                """
                                cur.execute(insert_sql, (
                                    f'BOOKING-{booking.id}',
                                    acc_type,
                                    acc_name,
                                    vendor_name,
                                    qty_float,
                                    qty_float,
                                    0,  # Issued qty doesn't add to available
                                    'Issue',
                                    logged_user
                                ))
                                
                                # 🔥 CRITICAL: Commit immediately so daily stock function can see this record
                                conn.commit()
                                
                                # Mark this accessory as issued in this booking session
                                issued_items_in_booking.add(acc_name)
                                
                                print(f"[BOOKING_RECEIVED_ITEMS] ✅ Inserted Issue record: {qty_float} units of {acc_type}/{acc_name}", file=sys.stderr, flush=True)
                                current_app.logger.info(f"✅ Issued {qty_float} units of {acc_type}/{acc_name} for booking {booking.id}")
                                
                                # Update daily stock for this accessory
                                try:
                                    from api.item_stocks_api import update_single_item_daily_stock
                                    update_single_item_daily_stock(acc_name)
                                    print(f"[BOOKING_RECEIVED_ITEMS] ✅ Updated daily stock for {acc_name}", file=sys.stderr, flush=True)
                                except Exception as daily_err:
                                    print(f"[BOOKING_RECEIVED_ITEMS] ⚠️ Failed to update daily stock: {daily_err}", file=sys.stderr, flush=True)
                            
                            except Exception as acc_err:
                                current_app.logger.error(f"Error processing accessory issuance: {acc_err}")
                                print(f"[BOOKING_RECEIVED_ITEMS] ❌ Error processing accessory: {acc_err}", file=sys.stderr, flush=True)
                                import traceback
                                traceback.print_exc()
                                continue
                    
                    conn.commit()
                    print(f"[BOOKING_RECEIVED_ITEMS] ✅ All items/accessories processed and committed", file=sys.stderr, flush=True)
                
                finally:
                    conn.close()
        
        except Exception as item_issue_err:
            current_app.logger.error(f"Error issuing items/accessories for booking {booking.id}: {item_issue_err}")
            print(f"[BOOKING_RECEIVED_ITEMS] ❌ Overall error: {item_issue_err}", file=sys.stderr, flush=True)
            import traceback
            traceback.print_exc()
            # Don't fail the booking status update if item issuance fails
        
        return jsonify({
        "message": f"Booking {new_status.lower()} successfully",
        "booking_id": booking.id
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating booking status: {str(e)}")
        return jsonify({"message": f"Error: {str(e)}"}), 500


# API endpoint to generate and download booking invoice as PDF
@equipment_booking_api.route('/equipment-bookings/<int:booking_id>/invoice', methods=['GET'])
def download_booking_invoice(booking_id):
    try:
        # Find the booking
        booking = EquipmentBooking.query.get(booking_id)
        if not booking:
            return jsonify({"error": "Booking not found"}), 404
        
        # Get equipment details
        equipment = models.Equipment.query.filter_by(id=booking.equipment_id).first()
        equipment_name = equipment.equipment_name if equipment else "Unknown Equipment"
        
        # Create PDF in memory
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
        
        # Container for the 'Flowable' objects
        elements = []
        
        # Define styles
        styles = getSampleStyleSheet()
        
        # Company name style
        company_name_style = ParagraphStyle(
            'CompanyName',
            parent=styles['Heading1'],
            fontSize=22,
            textColor=colors.HexColor('#1a237e'),
            spaceAfter=2,
            fontName='Helvetica-Bold',
            alignment=TA_LEFT
        )
        
        company_tagline_style = ParagraphStyle(
            'CompanyTagline',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#455a64'),
            spaceAfter=4,
            alignment=TA_LEFT
        )
        
        invoice_header_style = ParagraphStyle(
            'InvoiceHeader',
            parent=styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#d32f2f'),
            fontName='Helvetica-Bold',
            alignment=TA_RIGHT
        )
        
        small_text_style = ParagraphStyle(
            'SmallText',
            parent=styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#546e7a'),
            alignment=TA_RIGHT
        )
        
        section_heading_style = ParagraphStyle(
            'SectionHeading',
            parent=styles['Heading2'],
            fontSize=11,
            textColor=colors.HexColor('#ffffff'),
            fontName='Helvetica-Bold',
            spaceAfter=6,
            spaceBefore=8
        )
        
        # ===== HEADER SECTION WITH COMPANY AND INVOICE DETAILS =====
        header_data = [
            [
                Paragraph("SmartLab Equipment Portal", company_name_style),
                Paragraph("TAX INVOICE", invoice_header_style)
            ],
            [
                Paragraph("Exultsoft Technologies Pvt. Ltd.", company_tagline_style),
                Paragraph(f"Invoice No: <b>INV-{booking.id:06d}</b>", small_text_style)
            ],
            [
                Paragraph("Lab Equipment Management System", company_tagline_style),
                Paragraph(f"Invoice Date: <b>{datetime.now().strftime('%d %B, %Y')}</b>", small_text_style)
            ],
            [
                Paragraph("GST Registered", company_tagline_style),
                Paragraph(f"Booking ID: <b>BK-{booking.id}</b>", small_text_style)
            ]
        ]
        
        header_table = Table(header_data, colWidths=[3.5*inch, 3*inch])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (0, -1), 0),
            ('RIGHTPADDING', (1, 0), (1, -1), 0),
        ]))
        elements.append(header_table)
        elements.append(Spacer(1, 0.15*inch))
        
        # Horizontal line separator
        line = Table([['']], colWidths=[7*inch])
        line.setStyle(TableStyle([
            ('LINEABOVE', (0, 0), (-1, 0), 2, colors.HexColor('#1a237e')),
            ('LINEBELOW', (0, 0), (-1, 0), 0.5, colors.HexColor('#90a4ae'))
        ]))
        elements.append(line)
        elements.append(Spacer(1, 0.15*inch))
        
        # ===== BILLING INFORMATION SECTION =====
        billing_header = Table([[Paragraph("BILLING DETAILS", section_heading_style)]], colWidths=[7*inch])
        billing_header.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#1976d2')),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        elements.append(billing_header)
        
        billing_info = [
            ['Customer Name:', booking.user_name or 'N/A', 'Booking Date:', booking.booking_date.strftime('%d %b, %Y') if booking.booking_date else 'N/A'],
            ['User ID:', booking.user_display_id or booking.user_id or 'N/A', 'Booking Status:', booking.status.upper()]
        ]
        
        billing_table = Table(billing_info, colWidths=[1.3*inch, 2*inch, 1.3*inch, 2.4*inch])
        billing_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f5f5f5')),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#263238')),
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
            ('FONTNAME', (3, 0), (3, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cfd8dc'))
        ]))
        elements.append(billing_table)
        elements.append(Spacer(1, 0.2*inch))
        
        # ===== ITEMIZED BOOKING DETAILS TABLE =====
        item_header = Table([[Paragraph("BOOKING DETAILS", section_heading_style)]], colWidths=[7*inch])
        item_header.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#1976d2')),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        elements.append(item_header)
        
        # Calculate rate per hour
        subtotal = float(booking.price) if booking.price else 0.0
        duration = float(booking.duration) if booking.duration else 1.0
        rate_per_hour = subtotal / duration if duration > 0 else 0.0
        
        equipment_data = [
            ['Item Description', 'Date', 'Time', 'Duration', 'Rate/Hr', 'Amount'],
            [
                equipment_name,
                booking.booking_date.strftime('%d %b, %Y') if booking.booking_date else 'N/A',
                f"{booking.start_time.strftime('%H:%M') if booking.start_time else 'N/A'} - {booking.end_time.strftime('%H:%M') if booking.end_time else 'N/A'}",
                f"{booking.duration} hrs" if booking.duration else 'N/A',
                f"₹ {rate_per_hour:.2f}",
                f"₹ {subtotal:.2f}"
            ]
        ]
        
        equipment_table = Table(equipment_data, colWidths=[2.2*inch, 1.2*inch, 1.2*inch, 0.8*inch, 0.8*inch, 0.8*inch])
        equipment_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#37474f')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),
            ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('TOPPADDING', (0, 0), (-1, 0), 8),
            ('BACKGROUND', (0, 1), (-1, -1), colors.white),
            ('TEXTCOLOR', (0, 1), (-1, -1), colors.HexColor('#263238')),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cfd8dc')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 8),
            ('TOPPADDING', (0, 1), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6)
        ]))
        elements.append(equipment_table)
        elements.append(Spacer(1, 0.05*inch))
        
        # Purpose section (compact)
        purpose_text = booking.purpose or 'Not specified'
        purpose_data = [['Purpose:', purpose_text]]
        purpose_table = Table(purpose_data, colWidths=[1*inch, 6*inch])
        purpose_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fafafa')),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#546e7a')),
            ('FONTNAME', (0, 0), (0, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('VALIGN', (0, 0), (-1, -1), 'TOP')
        ]))
        elements.append(purpose_table)
        elements.append(Spacer(1, 0.15*inch))
        
        # Chemicals section (if any) - Compact format
        try:
            chemicals = json.loads(booking.chemicals) if booking.chemicals else []
            if chemicals and len(chemicals) > 0:
                chem_header = Table([[Paragraph("CHEMICALS REQUIRED", section_heading_style)]], colWidths=[7*inch])
                chem_header.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#388e3c')),
                    ('LEFTPADDING', (0, 0), (-1, -1), 8),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ]))
                elements.append(chem_header)
                
                chem_data = [['Chemical Name', 'Quantity', 'Unit']]
                for chem in chemicals:
                    chem_data.append([
                        chem.get('chemical_name', 'N/A'),
                        str(chem.get('qty', 'N/A')),
                        chem.get('unit', 'N/A')
                    ])
                chem_table = Table(chem_data, colWidths=[4.5*inch, 1.25*inch, 1.25*inch])
                chem_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#66bb6a')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.white),
                    ('TEXTCOLOR', (0, 1), (-1, -1), colors.HexColor('#263238')),
                    ('FONTSIZE', (0, 1), (-1, -1), 8),
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cfd8dc')),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                    ('TOPPADDING', (0, 0), (-1, -1), 6),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6)
                ]))
                elements.append(chem_table)
                elements.append(Spacer(1, 0.1*inch))
        except:
            pass
        
        # Accessories/Items section (if any) - Compact format
        try:
            accessories = json.loads(booking.accessories) if booking.accessories else []
            if accessories and len(accessories) > 0:
                acc_header = Table([[Paragraph("ACCESSORIES/ITEMS REQUIRED", section_heading_style)]], colWidths=[7*inch])
                acc_header.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f57c00')),
                    ('LEFTPADDING', (0, 0), (-1, -1), 8),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ]))
                elements.append(acc_header)
                
                acc_data = [['Accessory Type', 'Item Name', 'Quantity']]
                for acc in accessories:
                    acc_data.append([
                        acc.get('accessory_type', 'N/A'),
                        acc.get('item_name', 'N/A'),
                        str(acc.get('qty', 'N/A'))
                    ])
                acc_table = Table(acc_data, colWidths=[2.3*inch, 3.4*inch, 1.3*inch])
                acc_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#ff9800')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('ALIGN', (2, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.white),
                    ('TEXTCOLOR', (0, 1), (-1, -1), colors.HexColor('#263238')),
                    ('FONTSIZE', (0, 1), (-1, -1), 8),
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cfd8dc')),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                    ('TOPPADDING', (0, 0), (-1, -1), 6),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6)
                ]))
                elements.append(acc_table)
                elements.append(Spacer(1, 0.1*inch))
        except:
            pass
        
        # ===== PRICE SUMMARY SECTION (Professional E-commerce Style) =====
        elements.append(Spacer(1, 0.15*inch))
        
        # Calculate individual GST components
        subtotal = float(booking.price) if booking.price else 0.0
        gst_value = float(booking.gst_value) if booking.gst_value else 0.0
        total = float(booking.total) if booking.total else subtotal
        gst_type = booking.gst_type or 'N/A'
        
        # Get CGST and SGST percentages and amounts from equipment
        cgst_percent = float(equipment.cgst) if equipment and equipment.cgst else 0.0
        sgst_percent = float(equipment.sgst) if equipment and equipment.sgst else 0.0
        cgst_amount = (subtotal * cgst_percent / 100) if cgst_percent > 0 else 0.0
        sgst_amount = (subtotal * sgst_percent / 100) if sgst_percent > 0 else 0.0
        
        # Price breakdown table (right-aligned like Amazon/Flipkart)
        price_data = [
            ['Subtotal:', f'₹ {subtotal:.2f}'],
            ['CGST @ {:.1f}%:'.format(cgst_percent), f'₹ {cgst_amount:.2f}'],
            ['SGST @ {:.1f}%:'.format(sgst_percent), f'₹ {sgst_amount:.2f}'],
            ['Total Tax:', f'₹ {gst_value:.2f}'],
        ]
        
        price_table = Table(price_data, colWidths=[4.7*inch, 2.3*inch])
        price_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#546e7a')),
            ('LINEABOVE', (0, 0), (-1, 0), 0.5, colors.HexColor('#cfd8dc')),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (1, 0), (1, -1), 10),
        ]))
        elements.append(price_table)
        
        # GST Type badge
        gst_badge_data = [['', f'GST Type: {gst_type}']]
        gst_badge_table = Table(gst_badge_data, colWidths=[4.7*inch, 2.3*inch])
        gst_badge_table.setStyle(TableStyle([
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('FONTNAME', (1, 0), (1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (1, 0), (1, 0), 9),
            ('TEXTCOLOR', (1, 0), (1, 0), colors.HexColor('#1976d2')),
            ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#e3f2fd')),
            ('TOPPADDING', (1, 0), (1, 0), 4),
            ('BOTTOMPADDING', (1, 0), (1, 0), 4),
            ('RIGHTPADDING', (1, 0), (1, 0), 10),
            ('LEFTPADDING', (1, 0), (1, 0), 10),
        ]))
        elements.append(gst_badge_table)
        elements.append(Spacer(1, 0.05*inch))
        
        # Total Amount (Highlighted like e-commerce)
        total_data = [['TOTAL AMOUNT:', f'₹ {total:.2f}']]
        total_table = Table(total_data, colWidths=[4.7*inch, 2.3*inch])
        total_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, 0), 'RIGHT'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 14),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1a237e')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e8f5e9')),
            ('LINEABOVE', (0, 0), (-1, 0), 2, colors.HexColor('#1a237e')),
            ('LINEBELOW', (0, 0), (-1, 0), 2, colors.HexColor('#1a237e')),
            ('TOPPADDING', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
            ('LEFTPADDING', (0, 0), (0, 0), 10),
            ('RIGHTPADDING', (1, 0), (1, 0), 10),
        ]))
        elements.append(total_table)
        
        # ===== TERMS AND CONDITIONS =====
        elements.append(Spacer(1, 0.3*inch))
        
        terms_style = ParagraphStyle(
            'Terms',
            parent=styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#546e7a'),
            leading=11,
            alignment=TA_LEFT
        )
        
        terms_text = """
        <b>TERMS & CONDITIONS:</b><br/>
        • This is a computer-generated tax invoice.<br/>
        • Equipment must be used only for the purpose mentioned in the booking.<br/>
        • Any damage to the equipment will be charged separately.<br/>
        • Cancellation must be done 24 hours prior to booking time.<br/>
        • Payment terms: As per institutional policy.<br/>
        • For any queries, please contact the administration office.
        """
        
        terms_table = Table([[Paragraph(terms_text, terms_style)]], colWidths=[7*inch])
        terms_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fafafa')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#cfd8dc')),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        elements.append(terms_table)
        
        # ===== FOOTER =====
        elements.append(Spacer(1, 0.3*inch))
        
        footer_style = ParagraphStyle(
            'Footer',
            parent=styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#78909c'),
            alignment=TA_CENTER,
            leading=12
        )
        
        elements.append(Paragraph("Thank you for using SmartLab Equipment Portal!", footer_style))
        elements.append(Spacer(1, 0.05*inch))
        elements.append(Paragraph("For support, contact: support@smartlab.com | Phone: +91-XXX-XXX-XXXX", footer_style))
        elements.append(Spacer(1, 0.05*inch))
        elements.append(Paragraph("This is a system-generated invoice and does not require a physical signature.", footer_style))
        
        # Build PDF
        doc.build(elements)
        buffer.seek(0)
        
        # Send the PDF file
        return send_file(
            buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'Booking_Invoice_{booking.id}.pdf'
        )
        
    except Exception as e:
        current_app.logger.error(f"Error generating invoice: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Failed to generate invoice: {str(e)}"}), 500
    
    
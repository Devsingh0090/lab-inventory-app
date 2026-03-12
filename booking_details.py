from flask import Blueprint, current_app, jsonify, send_file, session
from api.equipment_booking_api import EquipmentBooking
from models import Equipment, Operator
import json
import pandas as pd
import io

booking_details_bp = Blueprint('booking_details_bp', __name__, url_prefix='/equipment_system/api')


@booking_details_bp.route('/booking_details', methods=['GET'])
def booking_details():
    try:
        # Determine operator from session and restrict bookings to assigned equipments
        operator_sid = session.get('operator_id')
        if not operator_sid:
            return jsonify([])

        operator = Operator.query.filter_by(operator_id=operator_sid).first()
        # If operator not found, return empty list
        if not operator:
            return jsonify([])

        allowed_ids = None
        if getattr(operator, 'assigned_equipments', None):
            if operator.assigned_equipments == 'ALL':
                allowed_ids = None
            else:
                try:
                    parsed = json.loads(operator.assigned_equipments)
                    allowed_ids = [str(x) for x in parsed]
                except Exception:
                    # Fallback: treat as single id string
                    allowed_ids = [str(operator.assigned_equipments)]

        # If allowed_ids is an empty list, user has no equipment access
        if isinstance(allowed_ids, list) and len(allowed_ids) == 0:
            return jsonify([])

        # Return bookings filtered by allowed equipments (or all if allowed_ids is None)
        if allowed_ids is None:
            bookings = EquipmentBooking.query.order_by(EquipmentBooking.booking_date.desc(), EquipmentBooking.start_time).all()
        else:
            bookings = EquipmentBooking.query.filter(EquipmentBooking.equipment_id.in_(allowed_ids)).order_by(EquipmentBooking.booking_date.desc(), EquipmentBooking.start_time).all()
        out = []
        for b in bookings:
            try:
                equipment = Equipment.query.filter_by(id=b.equipment_id).first()
                equipment_name = equipment.equipment_name if equipment else None
            except Exception:
                equipment_name = None

            out.append({
                'id': b.id,
                'equipment_id': b.equipment_id,
                'equipment_name': equipment_name,
                'user_id': b.user_id,
                'user_name': b.user_name,
                'user_display_id': b.user_display_id,
                'booking_date': b.booking_date.isoformat() if b.booking_date else None,
                'booking_date_formatted': b.booking_date.strftime('%Y-%m-%d') if b.booking_date else None,
                'start_time': b.start_time.strftime('%H:%M') if b.start_time else None,
                'end_time': b.end_time.strftime('%H:%M') if b.end_time else None,
                'duration': float(b.duration) if b.duration is not None else None,
                'price': float(b.price) if b.price is not None else 0.00,
                # Include JSON fields and convenience columns
                'chemicals': json.loads(b.chemicals) if getattr(b, 'chemicals', None) else [],
                'chemical_qty': json.loads(b.chemical_qty) if getattr(b, 'chemical_qty', None) else [],
                'accessories': json.loads(b.accessories) if getattr(b, 'accessories', None) else [],
                'accessory_types': [a.get('accessory_type') for a in (json.loads(b.accessories) if getattr(b, 'accessories', None) else []) if isinstance(a, dict) and a.get('accessory_type')],
                'items': json.loads(b.items) if getattr(b, 'items', None) else [],
                'item_qty': json.loads(b.item_qty) if getattr(b, 'item_qty', None) else [],
                'purpose': b.purpose,
                'status': b.status,
                'created_at': b.created_at.isoformat() if getattr(b, 'created_at', None) else None,
                'updated_at': b.updated_at.isoformat() if getattr(b, 'updated_at', None) else None
            })

        return jsonify(out)
    except Exception as e:
        current_app.logger.error(f"Error in booking_details API: {e}")
        return jsonify({'error': 'Internal server error', 'message': str(e)}), 500


@booking_details_bp.route('/download_booking_details_excel', methods=['GET'])
def download_booking_details_excel():
    try:
        # Fetch bookings scoped to current operator's assigned equipments
        operator_sid = session.get('operator_id')
        if not operator_sid:
            return jsonify({'error': 'Unauthorized'}), 403
        operator = Operator.query.filter_by(operator_id=operator_sid).first()
        if not operator:
            return jsonify({'error': 'Unauthorized'}), 403

        allowed_ids = None
        if getattr(operator, 'assigned_equipments', None):
            if operator.assigned_equipments == 'ALL':
                allowed_ids = None
            else:
                try:
                    parsed = json.loads(operator.assigned_equipments)
                    allowed_ids = [str(x) for x in parsed]
                except Exception:
                    allowed_ids = [str(operator.assigned_equipments)]

        if isinstance(allowed_ids, list) and len(allowed_ids) == 0:
            return jsonify({'error': 'No equipment access'}), 403

        if allowed_ids is None:
            bookings = EquipmentBooking.query.order_by(EquipmentBooking.booking_date.desc(), EquipmentBooking.start_time).all()
        else:
            bookings = EquipmentBooking.query.filter(EquipmentBooking.equipment_id.in_(allowed_ids)).order_by(EquipmentBooking.booking_date.desc(), EquipmentBooking.start_time).all()
        data = []
        for b in bookings:
            try:
                equipment = Equipment.query.filter_by(id=b.equipment_id).first()
                equipment_name = equipment.equipment_name if equipment else None
            except Exception as eq_err:
                equipment_name = None
                current_app.logger.error(f"Error fetching equipment for booking {b.id}: {eq_err}")
            # Parse chemicals safely: bookings historically stored chemicals as list of strings
            # or as list of objects like { "chemical_name": "HCl" }. Handle both.
            try:
                parsed_chemicals = json.loads(b.chemicals) if getattr(b, 'chemicals', None) else []
            except Exception:
                # If parsing fails, fall back to raw value (could already be a list)
                parsed_chemicals = b.chemicals if getattr(b, 'chemicals', None) else []

            chemical_names = []
            if isinstance(parsed_chemicals, list):
                for c in parsed_chemicals:
                    if isinstance(c, dict):
                        # try common keys
                        name = c.get('chemical_name') or c.get('name')
                        if not name:
                            # last resort: stringify the dict
                            name = str(c)
                    elif isinstance(c, str):
                        name = c
                    else:
                        name = str(c)

                    if name:
                        chemical_names.append(name)
            else:
                # single value
                chemical_names = [str(parsed_chemicals)] if parsed_chemicals else []

            data.append({
                'ID': b.id,
                'Equipment': equipment_name,
                'User Name': b.user_name,
                'User ID': b.user_id,
                'Date': b.booking_date.strftime('%Y-%m-%d') if b.booking_date else None,
                'Start Time': b.start_time.strftime('%H:%M') if b.start_time else None,
                'End Time': b.end_time.strftime('%H:%M') if b.end_time else None,
                'Duration (hrs)': float(b.duration) if b.duration is not None else None,
                'Price (₹)': float(b.price) if b.price is not None else 0.00,
                # Add our new columns to the Excel export
                'Chemicals': ', '.join(chemical_names),
                'Chemical Qty (with unit)': ', '.join(json.loads(b.chemical_qty) if getattr(b, 'chemical_qty', None) else []),
                'Accessory Type(s)': ', '.join([a.get('accessory_type') for a in (json.loads(b.accessories) if getattr(b, 'accessories', None) else []) if isinstance(a, dict) and a.get('accessory_type')]),
                'Item(s)': ', '.join(json.loads(b.items) if getattr(b, 'items', None) else []),
                'Item Qty': ', '.join(json.loads(b.item_qty) if getattr(b, 'item_qty', None) else []),
                'Status': b.status
            })
        import pandas as pd
        import io
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Bookings')
        output.seek(0)
        return send_file(output, download_name='booking_details.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        import traceback
        current_app.logger.error(f"Error in download_booking_details_excel: {e}\n{traceback.format_exc()}")
        return jsonify({'error': 'Internal server error', 'message': str(e)}), 500

from flask import Blueprint, render_template, request, jsonify, session, redirect, send_file
from models import db
from datetime import datetime
from sqlalchemy import or_, func
from functools import wraps
import pandas as pd
from io import BytesIO
import os
from openpyxl import Workbook
from openpyxl.styles import Alignment

equipment_slot_booking = Blueprint('equipment_slot_booking', __name__)

# Login required decorator for APIs (returns 401 JSON)
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('logged_in'):
            return jsonify({'error': 'Authentication required'}), 401
        return f(*args, **kwargs)
    return wrapper

# Simple Slot model defined here to avoid touching models.py directly
class Slot(db.Model):
    __tablename__ = 'equipment_slots'
    id = db.Column(db.Integer, primary_key=True)
    # Reduced schema: only keep the columns present in the DB.
    time_slot = db.Column(db.String(30))
    logged_user = db.Column(db.String(100))
    # The DB doesn't contain a separate `datetime` column; use `created_at`
    # (existing column) to represent the slot timestamp in JSON responses.
    operation = db.Column(db.String(30))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'time_slot': self.time_slot,
            'logged_user': self.logged_user,
            'datetime': self.created_at.strftime('%Y-%m-%d %H:%M:%S') if self.created_at else None,
            'operation': self.operation
        }

@equipment_slot_booking.route('/equipment_system/equipment_slot_booking')
def equipment_slot_booking_page():
    # Protect page view by redirecting to login if not authenticated
    if not session.get('logged_in'):
        return redirect('/equipment_system/login')
    return render_template('equipment_slot_booking.html')

# API to list/create slots
@equipment_slot_booking.route('/equipment_system/api/slots', methods=['GET','POST'])
@login_required
def slots_list_create():
    if request.method == 'GET':
        # Exclude records explicitly marked as deleted (case-insensitive) so the UI doesn't show them
        # (we keep the DB row for audit/history).
        slots = Slot.query.filter(or_(Slot.operation.is_(None), func.lower(Slot.operation) != 'delete')).order_by(Slot.created_at.desc()).all()
        return jsonify([s.to_dict() for s in slots])
    else:
        data = request.get_json() or {}
        try:
            # Expect a single time_slot string in format 'HH:MM - HH:MM'
            time_slot = (data.get('time_slot') or '').strip()
            if not time_slot:
                return jsonify({'success': False, 'message': 'time_slot is required and should be in "HH:MM - HH:MM" format'}), 400

            # Parse time_slot
            parts = [p.strip() for p in time_slot.split('-')]
            if len(parts) < 2:
                return jsonify({'success': False, 'message': 'time_slot must contain start and end time separated by -'}), 400
            try:
                new_start = datetime.strptime(parts[0], '%H:%M')
                new_end = datetime.strptime(parts[1], '%H:%M')
            except Exception:
                return jsonify({'success': False, 'message': 'Invalid time format in time_slot. Use HH:MM - HH:MM'}), 400
            if new_start >= new_end:
                return jsonify({'success': False, 'message': 'start time must be before end time'}), 400

            # Check for overlap with existing slots (global)
            # Ignore records marked as deleted (case-insensitive) so they don't block new slots.
            existing_slots = Slot.query.filter(or_(Slot.operation.is_(None), func.lower(Slot.operation) != 'delete')).all()
            for ex in existing_slots:
                try:
                    ex_parts = [p.strip() for p in (ex.time_slot or '').split('-')]
                    if len(ex_parts) < 2:
                        continue
                    ex_start = datetime.strptime(ex_parts[0], '%H:%M')
                    ex_end = datetime.strptime(ex_parts[1], '%H:%M')
                except Exception:
                    continue
                if new_start < ex_end and new_end > ex_start:
                    return jsonify({'success': False, 'message': f'Time slot overlaps with existing slot id={ex.id} ({ex.time_slot})'}), 400

            slot = Slot(
                time_slot=time_slot,
                logged_user=session.get('operator_id') or session.get('user_email') or 'system',
                operation='Add'
            )
            db.session.add(slot)
            db.session.commit()
            return jsonify({'success': True, 'slot': slot.to_dict()})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': str(e)}), 400

# GET single slot
@equipment_slot_booking.route('/equipment_system/api/slots/<int:slot_id>', methods=['GET','PUT','DELETE'])
@login_required
def slot_detail(slot_id):
    slot = Slot.query.get(slot_id)
    if not slot:
        return jsonify({'success': False, 'message': 'Slot not found'}), 404
    if request.method == 'GET':
        return jsonify(slot.to_dict())
    elif request.method == 'PUT':
        data = request.get_json() or {}
        try:
            time_slot = data.get('time_slot', slot.time_slot)
            if not time_slot:
                return jsonify({'success': False, 'message': 'time_slot is required'}), 400
            parts = [p.strip() for p in time_slot.split('-')]
            if len(parts) < 2:
                return jsonify({'success': False, 'message': 'time_slot must be in "HH:MM - HH:MM" format'}), 400
            try:
                new_start = datetime.strptime(parts[0], '%H:%M')
                new_end = datetime.strptime(parts[1], '%H:%M')
            except Exception:
                return jsonify({'success': False, 'message': 'Invalid time format in time_slot. Use HH:MM - HH:MM'}), 400
            if new_start >= new_end:
                return jsonify({'success': False, 'message': 'start time must be before end time'}), 400

            # Check overlaps with other slots (exclude self)
            # Ignore records marked as deleted (case-insensitive) so they don't block edits.
            existing_slots = Slot.query.filter(or_(Slot.operation.is_(None), func.lower(Slot.operation) != 'delete')).all()
            for ex in existing_slots:
                if ex.id == slot.id:
                    continue
                try:
                    ex_parts = [p.strip() for p in (ex.time_slot or '').split('-')]
                    if len(ex_parts) < 2:
                        continue
                    ex_start = datetime.strptime(ex_parts[0], '%H:%M')
                    ex_end = datetime.strptime(ex_parts[1], '%H:%M')
                except Exception:
                    continue
                if new_start < ex_end and new_end > ex_start:
                    return jsonify({'success': False, 'message': f'Time slot overlaps with existing slot id={ex.id} ({ex.time_slot})'}), 400

            slot.time_slot = time_slot
            slot.logged_user = session.get('operator_id') or session.get('user_email') or 'system'
            # Update created_at to reflect last operation time so the UI can show
            # a meaningful Date/Time without requiring an extra DB column.
            slot.created_at = datetime.utcnow()
            slot.operation = 'Edit'
            db.session.commit()
            return jsonify({'success': True, 'slot': slot.to_dict()})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': str(e)}), 400
    else: # DELETE
        try:
            # Instead of removing the record, update metadata so the DB keeps
            # a trace of who performed the delete and when. The front-end can
            # still remove the row from the UI after receiving success=True.
            slot.logged_user = session.get('operator_id') or session.get('user_email') or 'system'
            slot.created_at = datetime.utcnow()
            slot.operation = 'Delete'
            db.session.commit()
            return jsonify({'success': True, 'slot': slot.to_dict()})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': str(e)}), 400


# Download a simple Excel template for slots
@equipment_slot_booking.route('/equipment_system/api/slots/download-template', methods=['GET'])
@login_required
def download_slots_template():
    try:
        # Create a simple template using openpyxl so we can force text format
        wb = Workbook()
        ws = wb.active
        ws.title = 'Slots'

        # Instruction row to tell users the accepted format (keeps Excel from guessing)
        ws.cell(row=1, column=1, value='Please enter times in 24-hour HH:MM format (example: 07:30). Do NOT include seconds or AM/PM.')
        # Header
        ws.cell(row=2, column=1, value='Start Time')
        ws.cell(row=2, column=2, value='End Time')

        # Sample placeholder rows (as text) to guide users. Use explicit text values
        # so Excel does not automatically convert to timestamps with seconds/AM-PM.
        ws.cell(row=3, column=1, value='07:34')
        ws.cell(row=3, column=2, value='08:35')

        # Add several empty, text-formatted rows to reduce Excel auto-formatting for user input
        for r in range(4, 30):
            ws.cell(row=r, column=1, value='')
            ws.cell(row=r, column=2, value='')

        # Set column widths and ensure text alignment and text number format
        ws.column_dimensions['A'].width = 20
        ws.column_dimensions['B'].width = 20
        for r in ws['A2:B29']:
            for cell in r:
                cell.alignment = Alignment(horizontal='center')
                # Force cell to be text by setting explicit number_format for text
                cell.number_format = '@'

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', as_attachment=True, download_name='slots_template.xlsx')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Upload slots via Excel file. Accepts .xlsx or .xls
@equipment_slot_booking.route('/equipment_system/api/slots/upload-excel', methods=['POST'])
@login_required
def upload_slots_excel():
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ('.xlsx', '.xls'):
            return jsonify({'error': 'Please upload an Excel file (.xlsx or .xls)'}), 400

        # Read with pandas (openpyxl for xlsx)
        try:
            df = pd.read_excel(file, engine='openpyxl')
        except Exception:
            # try legacy xls via xlrd (if available)
            file.seek(0)
            df = pd.read_excel(file)

        # Accept either 'Time Slot' or 'Start Time'/'End Time' columns
        inserted = 0
        skipped = []

        # Preload existing active slots for overlap checks
        existing_slots = Slot.query.filter(or_(Slot.operation.is_(None), func.lower(Slot.operation) != 'delete')).all()
        existing_ranges = []
        for ex in existing_slots:
            try:
                p = [q.strip() for q in (ex.time_slot or '').split('-')]
                if len(p) >= 2:
                    ex_s = datetime.strptime(p[0], '%H:%M')
                    ex_e = datetime.strptime(p[1], '%H:%M')
                    existing_ranges.append((ex.id, ex_s, ex_e, ex.time_slot))
            except Exception:
                continue

        import re

        for idx, row in df.iterrows():
            row_num = idx + 2  # Excel-like row numbering (header=1)
            try:
                if 'Time Slot' in df.columns:
                    ts = row['Time Slot']
                    if pd.isna(ts) or not str(ts).strip():
                        skipped.append({'row': row_num, 'reason': 'Empty Time Slot'})
                        continue
                    time_slot = str(ts).strip()
                elif 'Start Time' in df.columns and 'End Time' in df.columns:
                    s = row['Start Time']
                    e = row['End Time']
                    if pd.isna(s) or pd.isna(e):
                        skipped.append({'row': row_num, 'reason': 'Missing Start or End time'})
                        continue

                    def fmt(t):
                        # Normalize various input types to 'HH:MM' 24-hour format.
                        if pd.isna(t):
                            raise ValueError('empty')
                        # If it's a pandas Timestamp or datetime
                        if hasattr(t, 'strftime'):
                            try:
                                return t.strftime('%H:%M')
                            except Exception:
                                pass
                        # If numeric (Excel time as fraction of day or hour integer)
                        if isinstance(t, (int, float)):
                            # If integer in 0-23 treat as hour
                            try:
                                iv = int(t)
                                if iv == t and 0 <= iv <= 23:
                                    return f"{iv:02d}:00"
                            except Exception:
                                pass
                            # Treat as fraction of day
                            try:
                                total_minutes = int(float(t) * 24 * 60)
                                hh = total_minutes // 60
                                mm = total_minutes % 60
                                if 0 <= hh <= 23 and 0 <= mm <= 59:
                                    return f"{hh:02d}:{mm:02d}"
                            except Exception:
                                pass

                        # If string, try to normalize common Excel/time artifacts then parse
                        sstr = str(t).strip()
                        # Remove trailing seconds if present (e.g., '07:34:00') and strip AM/PM
                        # Also remove any trailing timezone-like parts that pandas might include.
                        # Work on a copy to preserve original for debugging if needed.
                        sstr_clean = sstr
                        # Remove AM/PM (case-insensitive) and surrounding spaces
                        sstr_clean = re.sub(r'\s*(AM|PM)\b', '', sstr_clean, flags=re.IGNORECASE)
                        # Remove seconds portion if present (HH:MM:SS -> HH:MM)
                        msec = re.match(r'^(\d{1,2}):(\d{1,2}):(\d{1,2})(.*)$', sstr_clean)
                        if msec:
                            sstr_clean = f"{int(msec.group(1)):02d}:{int(msec.group(2)):02d}"
                        # Trim again
                        sstr = sstr_clean.strip()
                        # Try pandas parse
                        try:
                            parsed = pd.to_datetime(sstr, errors='coerce')
                            if not pd.isna(parsed):
                                return parsed.strftime('%H:%M')
                        except Exception:
                            pass

                        # Fallback: accept 'H:M' or 'HH:MM' numeric formats
                        m = re.match(r'^(\d{1,2})[:\.](\d{1,2})', sstr)
                        if m:
                            hh = int(m.group(1))
                            mm = int(m.group(2))
                            if 0 <= hh <= 23 and 0 <= mm <= 59:
                                return f"{hh:02d}:{mm:02d}"
                        # If nothing matched, raise to mark invalid
                        raise ValueError('Invalid time')

                    try:
                        start_norm = fmt(s)
                        end_norm = fmt(e)
                    except ValueError as ve:
                        skipped.append({'row': row_num, 'reason': 'Invalid Start/End time'})
                        continue

                    time_slot = f"{start_norm} - {end_norm}"
                else:
                    skipped.append({'row': row_num, 'reason': 'Missing required columns'})
                    continue

                # Validate time_slot format quickly
                parts = [p.strip() for p in time_slot.split('-')]
                if len(parts) < 2:
                    skipped.append({'row': row_num, 'reason': 'Invalid Time Slot format'})
                    continue
                try:
                    new_s = datetime.strptime(parts[0], '%H:%M')
                    new_e = datetime.strptime(parts[1], '%H:%M')
                except Exception:
                    skipped.append({'row': row_num, 'reason': 'Invalid time values'})
                    continue
                if new_s >= new_e:
                    skipped.append({'row': row_num, 'reason': 'Start time must be before end time'})
                    continue

                # Check overlaps with existing active slots
                conflict = None
                for ex_id, ex_s, ex_e, ex_str in existing_ranges:
                    if new_s < ex_e and new_e > ex_s:
                        conflict = (ex_id, ex_str)
                        break
                if conflict:
                    skipped.append({'row': row_num, 'reason': f'Overlaps existing slot id={conflict[0]} ({conflict[1]})'})
                    continue

                slot = Slot(time_slot=time_slot, logged_user=session.get('operator_id') or session.get('user_email') or 'system', operation='Add')
                db.session.add(slot)
                # Also add to existing_ranges to prevent later rows in same upload overlapping newly inserted ones
                existing_ranges.append((None, new_s, new_e, time_slot))
                inserted += 1
            except Exception as ex:
                skipped.append({'row': row_num, 'reason': str(ex)})
                continue
        db.session.commit()
        return jsonify({'message': f'Upload completed. Inserted {inserted} slots.', 'inserted': inserted, 'skipped': skipped})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500



from flask import Blueprint, request, jsonify, session, send_file
from models import db, Chemical, ChemicalCategory, Measurement, Location, Building, Department
import io
import pandas as pd

chemical_api = Blueprint('chemical_api', __name__, url_prefix='/equipment_system')

# Route to upload chemicals from Excel
@chemical_api.route('/api/chemicals/upload-excel', methods=['POST'])
def upload_chemicals_excel():
    import sys
    print('---UPLOAD DEBUG---', file=sys.stderr)
    print('request.files:', request.files, file=sys.stderr)
    if 'file' not in request.files:
        print('No file part in the request', file=sys.stderr)
        return jsonify({'message': 'No file part in the request'}), 400
    file = request.files['file']
    print('file.filename:', file.filename, file=sys.stderr)
    if file.filename == '':
        print('No selected file', file=sys.stderr)
        return jsonify({'message': 'No selected file'}), 400

    # Read Excel using safer approach:
    # - .xlsx -> use openpyxl
    # - .xls  -> use pyexcel (pyexcel + pyexcel-xls) to avoid dependency on old xlrd
    import os
    filename = getattr(file, 'filename', '') or ''
    ext = os.path.splitext(filename)[1].lower()

    if ext == '.xls':
        # Prefer pyexcel for old .xls files to avoid pandas/xlrd version problems
        try:
            import pyexcel
            import pyexcel_xls
        except ImportError:
            return jsonify({'error': "Reading .xls files requires 'pyexcel' and 'pyexcel-xls'. Please install: pip install pyexcel pyexcel-xls, or convert the file to .xlsx and upload."}), 400
        try:
            file.stream.seek(0)
            content = file.read()
            records = list(pyexcel.get_records(file_type='xls', file_content=content))
            if not records:
                return jsonify({'error': 'No data found in the .xls file.'}), 400
            df = pd.DataFrame(records)
            print('Excel columns (xls via pyexcel):', df.columns, file=sys.stderr)
        except Exception as e:
            import traceback
            print('Error reading .xls file via pyexcel:', str(e), file=sys.stderr)
            traceback.print_exc()
            return jsonify({'error': 'Failed to read .xls file', 'message': str(e), 'hint': "Try converting to .xlsx or install pyexcel/pyexcel-xls."}), 400
    else:
        # For .xlsx and other pandas-supported formats, use openpyxl engine
        try:
            try:
                import openpyxl  # noqa: F401
            except ImportError:
                return jsonify({'error': "Reading .xlsx files requires 'openpyxl'. Please install (pip install openpyxl) and restart the server."}), 400
            file.stream.seek(0)
            df = pd.read_excel(file, engine='openpyxl')
            print('Excel columns (xlsx):', df.columns, file=sys.stderr)
        except Exception as e:
            import traceback
            print('Error reading Excel file:', str(e), file=sys.stderr)
            traceback.print_exc()
            return jsonify({'error': 'Error reading Excel file', 'message': str(e), 'hint': "Ensure the file is a valid .xlsx file or try converting it."}), 400

    # Normalize columns: strip and lower
    df.columns = [str(col).strip().lower() for col in df.columns]
    # Accept both 'quantity' and 'qty' as valid
    quantity_col = None
    if 'quantity' in df.columns:
        quantity_col = 'quantity'
    elif 'qty' in df.columns:
        quantity_col = 'qty'
    else:
        print('Missing required column: quantity or qty', file=sys.stderr)
        return jsonify({'message': 'Missing required column: quantity or qty'}), 400
    # Other optional columns we support if present
    # Mapping from incoming excel column to our field name (lowercase keys)
    optional_cols = {
        'chemical name': 'chemical_name',
        'unit': 'unit',
        'location': 'location',
        'building': 'building',
        'department': 'department',
        'floor': 'floor',
        'room no.': 'room_no',
        'chemical category': 'chemical_category',
        'equipment name': 'equipment_name'
    }

    added = 0
    duplicates_skipped = 0
    invalid_qty_rows = []
    from datetime import datetime
    from models import Measurement
    # Get allowed units from Measurement table (symbols and names, case-insensitive)
    allowed_units = set()
    for m in Measurement.query.all():
        allowed_units.add(m.symbol.strip().lower())
        allowed_units.add(m.name.strip().lower())
    # Helper: resolve ids to names when user supplies an id value
    def _resolve_location_name(val):
        if not val or (isinstance(val, float) and pd.isna(val)):
            return None
        val = str(val).strip()
        # If val matches a Location id
        loc = Location.query.get(val)
        if loc:
            return loc.location_name
        # If val matches a Location name
        loc2 = Location.query.filter_by(location_name=val).first()
        if loc2:
            return loc2.location_name
        return val

    def _resolve_building_name(val):
        if not val or (isinstance(val, float) and pd.isna(val)):
            return None
        val = str(val).strip()
        b = Building.query.get(val)
        if b:
            return b.building_name
        b2 = Building.query.filter_by(building_name=val).first()
        if b2:
            return b2.building_name
        return val

    def _resolve_department_name(val):
        if not val or (isinstance(val, float) and pd.isna(val)):
            return None
        val = str(val).strip()
        d = Department.query.get(val)
        if d:
            return d.department
        d2 = Department.query.filter_by(department=val).first()
        if d2:
            return d2.department
        return val

    # Prepare a numeric sequence for new CHE IDs so we don't hit DB "no default id" errors.
    from sqlalchemy import func
    last_chem = Chemical.query.order_by(Chemical.id.desc()).first()
    if last_chem and last_chem.id and str(last_chem.id).startswith('CHE'):
        try:
            last_num = int(str(last_chem.id)[3:])
        except Exception:
            last_num = 0
    else:
        last_num = 0

    for idx, row in df.iterrows():
        chem_name = row.get('chemical name')
        unit = row.get('unit')
        # Resolve location/building/department ids to names when necessary
        location = _resolve_location_name(row.get('location'))
        building = _resolve_building_name(row.get('building'))
        department = _resolve_department_name(row.get('department'))
        floor = row.get('floor')
        room_no = row.get('room no.')
        chemical_category = row.get('chemical category')
        equipment_name = row.get('equipment name')
        # Validate unit
        if unit and unit.strip().lower() not in allowed_units:
            allowed_units_list = sorted(list(allowed_units))
            example_units = ', '.join(allowed_units_list[:3])
            if len(allowed_units_list) > 3:
                example_units += ', etc.'
            return jsonify({'message': f"Invalid unit of measurement '{unit}' in row {idx+2}. Only allowed units are: {example_units}"}), 400
        # Parse and validate quantity (coerce strings like '1,234' or '12 kg' -> 12)
        import re
        def _parse_quantity(v):
            # None/NaN
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return None
            # If numeric already
            try:
                if isinstance(v, (int, float)):
                    return float(v)
            except Exception:
                pass
            # If it's a string, try to extract numeric part
            if isinstance(v, str):
                s = v.strip().replace(',', '')
                m = re.search(r"[-+]?[0-9]*\.?[0-9]+", s)
                if m:
                    try:
                        return float(m.group())
                    except Exception:
                        return None
                return None
            # Last resort
            try:
                return float(v)
            except Exception:
                return None

        raw_qty = row.get(quantity_col)
        qty_val = _parse_quantity(raw_qty)
        if qty_val is None:
            # Record invalid qty and skip this row to avoid DB errors
            invalid_qty_rows.append({'row': idx + 2, 'value': raw_qty})
            continue

        # Check for duplicate (same name and same location/building/department/floor/room)
        exists = Chemical.query.filter_by(
            chemical_name=chem_name,
            location=location,
            building=building,
            department=department,
            floor=floor,
            room_no=room_no
        ).first()
        if exists:
            duplicates_skipped += 1
            continue
        # generate new id only when we're about to add
        new_id = f"CHE{last_num+1:02d}"
        # increment for next potential add
        last_num += 1

        chem = Chemical(
            id=new_id,
            chemical_name=chem_name,
            quantity=qty_val,
            unit=unit,
            location=location,
            building=building,
            department=department,
            floor=floor,
            room_no=room_no,
            chemical_category=chemical_category,
            equipment_name=equipment_name,
            current_stock=qty_val,
            usages=0,
            logged_user=session.get('operator_id'),
            operation='Add',
            qr_code=None
        )
        db.session.add(chem)
        added += 1
    db.session.commit()
    result_msg = f'{added} chemicals uploaded successfully. {duplicates_skipped} duplicates skipped.'
    if invalid_qty_rows:
        # include brief details about invalid quantity rows
        result_msg += f" {len(invalid_qty_rows)} rows skipped due to invalid quantity."
        # attach sample of invalid rows to help user diagnose
        sample = invalid_qty_rows[:10]
        # Return 400 so UI can surface an alert instead of a success toast
        return jsonify({'error': 'Invalid quantity values found', 'message': result_msg, 'invalid_rows_sample': sample}), 400

    return jsonify({'message': result_msg}), 201

@chemical_api.route('/api/chemicals', methods=['GET'])
def get_chemicals():
    try:
        chemicals = Chemical.query.filter(Chemical.operation != 'delete').all()
        return jsonify([chem.to_dict() for chem in chemicals])
    except Exception as e:
        import traceback
        print('Error in get_chemicals:', e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@chemical_api.route('/api/chemicals', methods=['POST'])
def add_chemical():
    data = request.json
    # Resolve incoming IDs to names (accept either IDs or names)
    def _resolve_location_name_val(val):
        if not val:
            return None
        val = str(val).strip()
        loc = Location.query.get(val)
        if loc:
            return loc.location_name
        loc2 = Location.query.filter_by(location_name=val).first()
        if loc2:
            return loc2.location_name
        return val

    def _resolve_building_name_val(val):
        if not val:
            return None
        val = str(val).strip()
        b = Building.query.get(val)
        if b:
            return b.building_name
        b2 = Building.query.filter_by(building_name=val).first()
        if b2:
            return b2.building_name
        return val

    def _resolve_department_name_val(val):
        if not val:
            return None
        val = str(val).strip()
        d = Department.query.get(val)
        if d:
            return d.department
        d2 = Department.query.filter_by(department=val).first()
        if d2:
            return d2.department
        return val

    # Apply resolution to incoming payload
    resolved_location = _resolve_location_name_val(data.get('location'))
    resolved_building = _resolve_building_name_val(data.get('building'))
    resolved_department = _resolve_department_name_val(data.get('department'))

    # Check for duplicate by chemical_name and location/building/department/floor/room_no
    exists = Chemical.query.filter_by(
        chemical_name=data.get('chemical_name'),
        location=resolved_location,
        building=resolved_building,
        department=resolved_department,
        floor=data.get('floor'),
        room_no=data.get('room_no')
    ).first()
    if exists:
        return jsonify({'message': 'Duplicate chemical in the same location already exists.'}), 409
    # Generate new CHE ID
    from sqlalchemy import func
    last_chem = Chemical.query.order_by(Chemical.id.desc()).first()
    if last_chem and last_chem.id and last_chem.id.startswith('CHE'):
        try:
            last_num = int(last_chem.id[3:])
        except Exception:
            last_num = 0
    else:
        last_num = 0
    new_id = f"CHE{last_num+1:02d}"

    # Quantity/value validation: ensure qty is provided
    qty = data.get('qty') if data.get('qty') is not None else data.get('quantity')
    if qty is None or str(qty).strip() == '':
        return jsonify({'message': 'Quantity (qty) is required.'}), 400
    try:
        # allow numeric strings
        _ = float(qty)
    except Exception:
        return jsonify({'message': 'Quantity (qty) must be a valid number.'}), 400

    # Auto-fetch chemical category from ChemicalCategory table based on chemical_name
    chemical_name = data.get('chemical_name')
    print(f"[DEBUG] Chemical name received: {chemical_name}")
    
    chemical_category_obj = ChemicalCategory.query.filter_by(chemical_name=chemical_name).filter(
        (ChemicalCategory.operation != 'delete') | (ChemicalCategory.operation == None)
    ).first()
    
    if chemical_category_obj:
        auto_category = chemical_category_obj.category
        print(f"[DEBUG] Fetched category: {auto_category}")
    else:
        auto_category = None
        print(f"[DEBUG] No category found for chemical name: {chemical_name}")

    # Prefer category submitted by client; otherwise use auto-fetched category
    final_category = data.get('chemical_category') or auto_category

    # Generate QR code data string (include key fields relevant to current schema)
    qr_data = f"{new_id},{chemical_name},{final_category},{data.get('qty')},{data.get('unit')},{data.get('location')},{data.get('building')},{data.get('department')},{data.get('floor')},{data.get('room_no')},{data.get('equipment_name')},{data.get('current_stock')},{data.get('usages', 0)}"
    # Debug: log category and qr payload
    try:
        import sys
        print(f"[DEBUG ADD] final_category={final_category}", file=sys.stderr)
        print(f"[DEBUG ADD] qr_data={qr_data}", file=sys.stderr)
    except Exception:
        pass
    # Generate QR code image as PNG and store as BLOB
    import qrcode
    from io import BytesIO
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(qr_data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    qr_blob = buffer.getvalue()
    chem = Chemical(
        id=new_id,
        chemical_name=chemical_name,
        chemical_category=final_category,
        quantity=data.get('qty'),
        unit=data.get('unit'),
        location=resolved_location,
        building=resolved_building,
        department=resolved_department,
        floor=data.get('floor'),
        room_no=data.get('room_no'),
        equipment_name=data.get('equipment_name'),
        current_stock=data.get('current_stock', data.get('qty')),
        usages=data.get('usages', 0),
        logged_user=(session.get('operator_id') or data.get('logged_user')),
        operation=data.get('operation'),
        qr_code=qr_blob
    )
    db.session.add(chem)
    db.session.commit()
    return jsonify({'message': 'Chemical added successfully', 'id': chem.id}), 201

@chemical_api.route('/api/chemicals/<string:chem_id>', methods=['PUT'])
def update_chemical(chem_id):
    chem = Chemical.query.get_or_404(chem_id)
    data = request.json
    
    # Auto-fetch chemical category from ChemicalCategory table if chemical_name is being updated
    chemical_name = data.get('chemical_name', chem.chemical_name)
    
    chemical_category_obj = ChemicalCategory.query.filter_by(chemical_name=chemical_name).filter(
        (ChemicalCategory.operation != 'delete') | (ChemicalCategory.operation == None)
    ).first()
    
    if chemical_category_obj:
        auto_category = chemical_category_obj.category
        print(f"[DEBUG EDIT] Fetched category: {auto_category} for chemical: {chemical_name}")
    else:
        auto_category = chem.chemical_category  # Keep existing if not found
        print(f"[DEBUG EDIT] No category found, keeping existing: {auto_category}")
    
    chem.chemical_name = chemical_name
    # If client explicitly provided a category, respect it; otherwise use auto_category
    client_category = data.get('chemical_category')
    if client_category:
        chem.chemical_category = client_category
    else:
        chem.chemical_category = auto_category
    # Resolve any incoming ids to names before updating
    def _resolve_location_name_val(val):
        if not val:
            return None
        val = str(val).strip()
        loc = Location.query.get(val)
        if loc:
            return loc.location_name
        loc2 = Location.query.filter_by(location_name=val).first()
        if loc2:
            return loc2.location_name
        return val

    def _resolve_building_name_val(val):
        if not val:
            return None
        val = str(val).strip()
        b = Building.query.get(val)
        if b:
            return b.building_name
        b2 = Building.query.filter_by(building_name=val).first()
        if b2:
            return b2.building_name
        return val

    def _resolve_department_name_val(val):
        if not val:
            return None
        val = str(val).strip()
        d = Department.query.get(val)
        if d:
            return d.department
        d2 = Department.query.filter_by(department=val).first()
        if d2:
            return d2.department
        return val

    chem.quantity = data.get('qty', chem.quantity)
    chem.unit = data.get('unit', chem.unit)
    # Use resolved values if provided, otherwise keep existing
    if 'location' in data:
        chem.location = _resolve_location_name_val(data.get('location')) or chem.location
    if 'building' in data:
        chem.building = _resolve_building_name_val(data.get('building')) or chem.building
    if 'department' in data:
        chem.department = _resolve_department_name_val(data.get('department')) or chem.department
    chem.floor = data.get('floor', chem.floor)
    chem.room_no = data.get('room_no', chem.room_no)
    chem.chemical_category = auto_category
    chem.equipment_name = data.get('equipment_name', chem.equipment_name)
    print(f"[DEBUG] Chemical name received: {data.get('chemical_name')}")
    chem.current_stock = data.get('current_stock', chem.current_stock)
    chem.usages = data.get('usages', chem.usages)
    # Update logged_user to session operator if available, else use provided value
    chem.logged_user = session.get('operator_id') or data.get('logged_user', chem.logged_user)
    chem.operation = data.get('operation', chem.operation)
    # Generate QR code data string for update
    qr_data = f"{chem.id},{chem.chemical_name},{chem.chemical_category},{chem.quantity},{chem.unit},{chem.location},{chem.building},{chem.department},{chem.floor},{chem.room_no},{chem.equipment_name},{chem.current_stock},{chem.usages}"
    # Debug: log category and qr payload for update
    try:
        import sys
        print(f"[DEBUG UPDATE] chem.chemical_category={chem.chemical_category}", file=sys.stderr)
        print(f"[DEBUG UPDATE] qr_data={qr_data}", file=sys.stderr)
    except Exception:
        pass
    import qrcode
    from io import BytesIO
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(qr_data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    qr_blob = buffer.getvalue()
    chem.qr_code = qr_blob
    db.session.commit()
    return jsonify({'message': 'Chemical updated successfully'})

@chemical_api.route('/api/chemicals/<string:chem_id>', methods=['DELETE'])
def delete_chemical(chem_id):
    chem = Chemical.query.get_or_404(chem_id)
    # Soft delete: set operation, logged_user, datetime
    chem.operation = 'delete'
    # Store operator_id (username-style id) in logged_user
    operator_id = session.get('operator_id')
    if operator_id:
        chem.logged_user = operator_id
    else:
        chem.logged_user = str(session.get('user_id', 'unknown'))
    from datetime import datetime
    chem.datetime = datetime.utcnow()
    db.session.commit()
    return jsonify({'message': 'Chemical marked as deleted'})


# Route to download all chemicals as Excel
@chemical_api.route('/api/chemicals/download-excel', methods=['GET'])
def download_chemicals_excel():
    chemicals = Chemical.query.all()
    # Convert to list of dicts
    data = [chem.to_dict() for chem in chemicals]
    if not data:
        # If no data, create empty DataFrame with headers (excluding qr_code)
        columns = ['id', 'chemical_name', 'quantity', 'unit', 'location', 'building', 'department', 'floor', 'room_no', 'chemical_category', 'equipment_name', 'current_stock', 'usages', 'logged_user', 'datetime', 'operation']
        df = pd.DataFrame(columns=columns)
    else:
        df = pd.DataFrame(data)
        # Remove qr_code column if present
        if 'qr_code' in df.columns:
            df = df.drop(columns=['qr_code'])
    # Rename columns for Excel readability
    col_map = {
        'id': 'ID',
        'chemical_name': 'Chemical Name',
        'quantity': 'Quantity',
        'unit': 'Unit',
        'location': 'Location',
        'building': 'Building',
        'department': 'Department',
        'floor': 'Floor',
        'room_no': 'Room No.',
        'chemical_category': 'Chemical Category',
        'equipment_name': 'Equipment Name',
        'current_stock': 'Current Stock',
        'usages': 'Usages',
        'logged_user': 'Logged User',
        'datetime': 'Date/Time',
        'operation': 'Operation',
    }
    df = df.rename(columns=col_map)
    # Write to Excel in memory
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Chemicals')
    output.seek(0)
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='chemicals.xlsx'
    )
# QR code generation route
@chemical_api.route('/api/qrcode/<path:data>')
def generate_qrcode(data):
    import qrcode
    import io
    img = qrcode.make(data)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png')
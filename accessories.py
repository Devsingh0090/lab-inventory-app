from flask import Blueprint, render_template, request, jsonify, session, send_file
from models import db, AccessoryType, AccessoryItem
from io import BytesIO
import pandas as pd
from openpyxl import Workbook

accessories_bp = Blueprint('accessories', __name__)

@accessories_bp.route('/equipment_system/accessories', methods=['GET'])
def accessories_page():
    return render_template('accessories.html')

# Accessory Types API
@accessories_bp.route('/equipment_system/api/accessory_types', methods=['GET'])
def get_accessory_types():
    types = AccessoryType.query.filter(AccessoryType.operation != 'Delete').order_by(AccessoryType.id).all()
    return jsonify([t.to_dict() for t in types])

@accessories_bp.route('/equipment_system/api/accessory_types', methods=['POST'])
def add_accessory_type():
    data = request.get_json()
    name = data.get('type_name')
    logged_user = session.get('operator_id') or session.get('user_id') or data.get('logged_user')
    operation = data.get('operation', 'Add')
    if not name:
        return jsonify({'success': False, 'error': 'Type name required'}), 400
    if AccessoryType.query.filter_by(type_name=name).first():
        return jsonify({'success': False, 'error': 'Duplicate type'}), 400
    new = AccessoryType(type_name=name)
    if logged_user is not None:
        new.logged_user = logged_user
    if operation is not None:
        new.operation = operation
    db.session.add(new)
    db.session.commit()
    return jsonify({'success': True, 'type': new.to_dict()})

@accessories_bp.route('/equipment_system/api/accessory_types/<int:type_id>', methods=['PUT'])
def update_accessory_type(type_id):
    obj = AccessoryType.query.get(type_id)
    if not obj:
        return jsonify({'success': False, 'error': 'Type not found'}), 404
    data = request.get_json()
    new_name = data.get('type_name')
    if new_name:
        existing = AccessoryType.query.filter(AccessoryType.type_name == new_name, AccessoryType.id != type_id).first()
        if existing:
            return jsonify({'success': False, 'error': 'Duplicate type name'}), 400
        obj.type_name = new_name
    obj.logged_user = session.get('operator_id') or session.get('user_id') or getattr(obj, 'logged_user', None)
    obj.operation = 'Edit'
    db.session.commit()
    return jsonify({'success': True, 'type': obj.to_dict()})

@accessories_bp.route('/equipment_system/api/accessory_types/<int:type_id>', methods=['DELETE'])
def delete_accessory_type(type_id):
    obj = AccessoryType.query.get(type_id)
    if not obj:
        return jsonify({'success': False, 'error': 'Type not found'}), 404
    obj.logged_user = session.get('operator_id') or session.get('user_id') or getattr(obj, 'logged_user', None)
    obj.operation = 'Delete'
    db.session.commit()
    return jsonify({'success': True})

# Accessory Items API
@accessories_bp.route('/equipment_system/api/accessories', methods=['GET'])
def get_accessories():
    items = AccessoryItem.query.filter(AccessoryItem.operation != 'Delete').order_by(AccessoryItem.id).all()
    return jsonify([i.to_dict() for i in items])

@accessories_bp.route('/equipment_system/api/accessories', methods=['POST'])
def add_accessory_item():
    data = request.get_json()
    accessory_type = data.get('accessory_type')
    item_name = data.get('item_name')
    logged_user = session.get('operator_id') or session.get('user_id') or data.get('logged_user')
    operation = data.get('operation', 'Add')
    if not accessory_type or not item_name:
        return jsonify({'success': False, 'error': 'Type and item name required'}), 400
    new = AccessoryItem(accessory_type=accessory_type, item_name=item_name)
    if logged_user is not None:
        new.logged_user = logged_user
    if operation is not None:
        new.operation = operation
    db.session.add(new)
    db.session.commit()
    return jsonify({'success': True, 'item': new.to_dict()})

@accessories_bp.route('/equipment_system/api/accessories/<int:item_id>', methods=['PUT'])
def update_accessory_item(item_id):
    obj = AccessoryItem.query.get(item_id)
    if not obj:
        return jsonify({'success': False, 'error': 'Item not found'}), 404
    data = request.get_json()
    accessory_type = data.get('accessory_type')
    item_name = data.get('item_name')
    if accessory_type is not None:
        obj.accessory_type = accessory_type
    if item_name is not None:
        obj.item_name = item_name
    obj.logged_user = session.get('operator_id') or session.get('user_id') or getattr(obj, 'logged_user', None)
    obj.operation = 'Edit'
    db.session.commit()
    return jsonify({'success': True, 'item': obj.to_dict()})

@accessories_bp.route('/equipment_system/api/accessories/<int:item_id>', methods=['DELETE'])
def delete_accessory_item(item_id):
    obj = AccessoryItem.query.get(item_id)
    if not obj:
        return jsonify({'success': False, 'error': 'Item not found'}), 404
    obj.logged_user = session.get('operator_id') or session.get('user_id') or getattr(obj, 'logged_user', None)
    obj.operation = 'Delete'
    db.session.commit()
    return jsonify({'success': True})


# Excel routes for Accessory Types
@accessories_bp.route('/equipment_system/api/accessory_types/download-template', methods=['GET'])
def download_accessory_type_template():
    try:
        wb = Workbook()
        ws = wb.active
        ws.title = 'Accessory Types Template'
        
        headers = ['Type Name']
        ws.append(headers)
        ws.freeze_panes = 'A2'
        
        bio = BytesIO()
        wb.save(bio)
        bio.seek(0)
        return send_file(bio, download_name='accessory_types_template.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@accessories_bp.route('/equipment_system/api/accessory_types/upload-excel', methods=['POST'])
def upload_accessory_types_excel():
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided. Make sure the form field name is "file".'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected. Please choose a file to upload.'}), 400

        # Get file size by reading content first
        file.stream.seek(0)
        file_content = file.read()
        actual_size = len(file_content)
        print(f"DEBUG: File received - Name: {file.filename}, Actual size: {actual_size}")
        
        if not file.filename.lower().endswith(('.xlsx', '.xls')):
            return jsonify({'error': 'Please upload an Excel file (.xlsx or .xls)'}), 400

        if actual_size == 0:
            return jsonify({'error': 'Uploaded file is empty. Please check your file and try again.'}), 400

        # Read Excel file
        try:
            ext = file.filename.lower().split('.')[-1]
            print(f"DEBUG: File extension detected: {ext}")
            
            if ext == 'xls':
                try:
                    import pyexcel
                    import pyexcel_xls
                except ImportError:
                    return jsonify({'error': "Reading .xls files requires 'pyexcel' and 'pyexcel-xls'. Please install (pip install pyexcel pyexcel-xls) or upload a .xlsx file."}), 400
                try:
                    print(f"DEBUG: Attempting to read .xls file with pyexcel")
                    records = list(pyexcel.get_records(file_type='xls', file_content=file_content))
                    if not records:
                        return jsonify({'error': 'No data found in the .xls file.'}), 400
                    df = pd.DataFrame(records)
                    print(f"DEBUG: Successfully read .xls file, DataFrame shape: {df.shape}")
                except Exception as e:
                    print(f"DEBUG: Error reading .xls file: {str(e)}")
                    return jsonify({'error': f"Failed to read .xls file: {str(e)}. Try converting to .xlsx format."}), 400
            elif ext == 'xlsx':
                try:
                    try:
                        import openpyxl
                    except ImportError:
                        return jsonify({'error': "Reading .xlsx files requires 'openpyxl'. Please install (pip install openpyxl) and restart the server."}), 400
                    print(f"DEBUG: Attempting to read .xlsx file with openpyxl")
                    file_buffer = BytesIO(file_content)
                    df = pd.read_excel(file_buffer, engine='openpyxl')
                    print(f"DEBUG: Successfully read Excel file, DataFrame shape: {df.shape}")
                except Exception as e:
                    print(f"DEBUG: Error reading Excel file: {str(e)}")
                    return jsonify({'error': f"Failed to read .xlsx file: {str(e)}. Ensure the file is a valid .xlsx file."}), 400
            else:
                return jsonify({'error': 'Please upload an Excel file with .xls or .xlsx extension.'}), 400
        except Exception as e:
            return jsonify({'error': f'Error processing file: {str(e)}'}), 400

        # Normalize column names
        def normalize_key(s):
            return str(s).strip().lower().replace(' ', '').replace('_', '').replace('-', '')
        
        col_map = {}
        for col in df.columns:
            norm_col = normalize_key(col)
            if norm_col in ['typename', 'type', 'name', 'accessorytype']:
                col_map[col] = 'type_name'

        df.rename(columns=col_map, inplace=True)
        
        # Check required columns
        required_columns = ['type_name']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            return jsonify({'error': f'Missing required columns: {", ".join(missing_columns)}. Columns found: {df.columns.tolist()}'}), 400
        
        added_count = 0
        updated_count = 0
        errors = []
        
        for index, row in df.iterrows():
            try:
                # Skip blank rows
                if row.isnull().all() or not str(row.get('type_name', '')).strip():
                    continue

                type_name = str(row.get('type_name', '')).strip() if not pd.isna(row.get('type_name')) else ''
                
                if not type_name:
                    errors.append(f"Row {index + 2}: Missing Type Name")
                    continue

                # Check if type exists by name
                existing_type = AccessoryType.query.filter_by(type_name=type_name).first()
                operator_id = session.get('operator_id') or session.get('user_id')
                
                if existing_type:
                    # Type already exists - check if it's deleted, if yes reactivate, else skip (no changes)
                    if existing_type.operation == 'Delete':
                        existing_type.operation = 'Add'
                        existing_type.logged_user = operator_id
                        updated_count += 1
                    # else: no changes, skip silently (don't count as updated)
                else:
                    # Create new type
                    new_type = AccessoryType(
                        type_name=type_name,
                        logged_user=operator_id,
                        operation='Add'
                    )
                    db.session.add(new_type)
                    added_count += 1

            except Exception as e:
                errors.append(f'Row {index + 2}: {str(e)}')

        db.session.commit()
        
        result = {
            'message': f'Excel upload completed. Added: {added_count}, Updated: {updated_count}',
            'added': added_count,
            'updated': updated_count
        }
        
        if errors:
            result['errors'] = errors
        
        return jsonify(result)
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@accessories_bp.route('/equipment_system/api/accessory_types/download-excel', methods=['GET'])
def download_accessory_types_excel():
    try:
        types = AccessoryType.query.filter(AccessoryType.operation != 'Delete').all()
        data = []
        for t in types:
            data.append({
                'ID': t.id,
                'Type Name': t.type_name,
                'Logged User': getattr(t, 'logged_user', ''),
                'Date/Time': getattr(t, 'created_at', ''),
                'Operation': getattr(t, 'operation', '')
            })

        df = pd.DataFrame(data)
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Accessory Types', index=False)
        output.seek(0)
        return send_file(output, download_name='accessory_types_details.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        print(f"Error generating accessory types Excel: {e}")
        return jsonify({'error': str(e)}), 500


# Excel routes for Accessory Items
@accessories_bp.route('/equipment_system/api/accessories/download-template', methods=['GET'])
def download_accessory_item_template():
    try:
        wb = Workbook()
        ws = wb.active
        ws.title = 'Accessory Items Template'
        
        headers = ['Accessory Type', 'Item Name']
        ws.append(headers)
        ws.freeze_panes = 'A2'
        
        bio = BytesIO()
        wb.save(bio)
        bio.seek(0)
        return send_file(bio, download_name='accessory_items_template.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@accessories_bp.route('/equipment_system/api/accessories/upload-excel', methods=['POST'])
def upload_accessory_items_excel():
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided. Make sure the form field name is "file".'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected. Please choose a file to upload.'}), 400

        # Get file size by reading content first
        file.stream.seek(0)
        file_content = file.read()
        actual_size = len(file_content)
        print(f"DEBUG: File received - Name: {file.filename}, Actual size: {actual_size}")
        
        if not file.filename.lower().endswith(('.xlsx', '.xls')):
            return jsonify({'error': 'Please upload an Excel file (.xlsx or .xls)'}), 400

        if actual_size == 0:
            return jsonify({'error': 'Uploaded file is empty. Please check your file and try again.'}), 400

        # Read Excel file
        try:
            ext = file.filename.lower().split('.')[-1]
            print(f"DEBUG: File extension detected: {ext}")
            
            if ext == 'xls':
                try:
                    import pyexcel
                    import pyexcel_xls
                except ImportError:
                    return jsonify({'error': "Reading .xls files requires 'pyexcel' and 'pyexcel-xls'. Please install (pip install pyexcel pyexcel-xls) or upload a .xlsx file."}), 400
                try:
                    print(f"DEBUG: Attempting to read .xls file with pyexcel")
                    records = list(pyexcel.get_records(file_type='xls', file_content=file_content))
                    if not records:
                        return jsonify({'error': 'No data found in the .xls file.'}), 400
                    df = pd.DataFrame(records)
                    print(f"DEBUG: Successfully read .xls file, DataFrame shape: {df.shape}")
                except Exception as e:
                    print(f"DEBUG: Error reading .xls file: {str(e)}")
                    return jsonify({'error': f"Failed to read .xls file: {str(e)}. Try converting to .xlsx format."}), 400
            elif ext == 'xlsx':
                try:
                    try:
                        import openpyxl
                    except ImportError:
                        return jsonify({'error': "Reading .xlsx files requires 'openpyxl'. Please install (pip install openpyxl) and restart the server."}), 400
                    print(f"DEBUG: Attempting to read .xlsx file with openpyxl")
                    file_buffer = BytesIO(file_content)
                    df = pd.read_excel(file_buffer, engine='openpyxl')
                    print(f"DEBUG: Successfully read Excel file, DataFrame shape: {df.shape}")
                except Exception as e:
                    print(f"DEBUG: Error reading Excel file: {str(e)}")
                    return jsonify({'error': f"Failed to read .xlsx file: {str(e)}. Ensure the file is a valid .xlsx file."}), 400
            else:
                return jsonify({'error': 'Please upload an Excel file with .xls or .xlsx extension.'}), 400
        except Exception as e:
            return jsonify({'error': f'Error processing file: {str(e)}'}), 400

        # Normalize column names
        def normalize_key(s):
            return str(s).strip().lower().replace(' ', '').replace('_', '').replace('-', '')
        
        col_map = {}
        for col in df.columns:
            norm_col = normalize_key(col)
            if norm_col in ['accessorytype', 'type', 'typename']:
                col_map[col] = 'accessory_type'
            elif norm_col in ['itemname', 'item', 'name']:
                col_map[col] = 'item_name'

        df.rename(columns=col_map, inplace=True)
        
        # Check required columns
        required_columns = ['accessory_type', 'item_name']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            return jsonify({'error': f'Missing required columns: {", ".join(missing_columns)}. Columns found: {df.columns.tolist()}'}), 400
        
        # Get all valid accessory types for validation
        valid_types = {t.type_name.strip().lower(): t.type_name for t in AccessoryType.query.filter(AccessoryType.operation != 'Delete').all()}
        
        added_count = 0
        updated_count = 0
        errors = []
        
        for index, row in df.iterrows():
            try:
                # Skip blank rows
                if row.isnull().all():
                    continue

                accessory_type = str(row.get('accessory_type', '')).strip() if not pd.isna(row.get('accessory_type')) else ''
                item_name = str(row.get('item_name', '')).strip() if not pd.isna(row.get('item_name')) else ''
                
                # Validate required fields
                row_errors = []
                if not accessory_type:
                    row_errors.append("Missing Accessory Type")
                if not item_name:
                    row_errors.append("Missing Item Name")
                
                if row_errors:
                    errors.append(f"Row {index + 2}: {', '.join(row_errors)}")
                    continue

                # Validate that Accessory Type exists
                if accessory_type.lower() not in valid_types:
                    errors.append(f"Row {index + 2}: Accessory Type '{accessory_type}' does not exist. Please add this type first or use an existing type.")
                    continue
                
                # Use the exact case from database
                accessory_type_exact = valid_types[accessory_type.lower()]

                # Check if item exists
                existing_item = AccessoryItem.query.filter_by(accessory_type=accessory_type_exact, item_name=item_name).first()
                operator_id = session.get('operator_id') or session.get('user_id')
                
                if existing_item:
                    # Item already exists - check if deleted, reactivate; else skip
                    if existing_item.operation == 'Delete':
                        existing_item.operation = 'Add'
                        existing_item.logged_user = operator_id
                        updated_count += 1
                    # else: no changes, skip silently
                else:
                    # Create new item
                    new_item = AccessoryItem(
                        accessory_type=accessory_type_exact,
                        item_name=item_name,
                        logged_user=operator_id,
                        operation='Add'
                    )
                    db.session.add(new_item)
                    added_count += 1

            except Exception as e:
                errors.append(f'Row {index + 2}: {str(e)}')

        db.session.commit()
        
        result = {
            'message': f'Excel upload completed. Added: {added_count}, Updated: {updated_count}',
            'added': added_count,
            'updated': updated_count
        }
        
        if errors:
            result['errors'] = errors
        
        return jsonify(result)
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@accessories_bp.route('/equipment_system/api/accessories/download-excel', methods=['GET'])
def download_accessories_excel():
    try:
        items = AccessoryItem.query.filter(AccessoryItem.operation != 'Delete').all()
        data = []
        for i in items:
            data.append({
                'ID': i.id,
                'Accessory Type': i.accessory_type,
                'Item Name': i.item_name,
                'Logged User': getattr(i, 'logged_user', ''),
                'Date/Time': getattr(i, 'created_at', ''),
                'Operation': getattr(i, 'operation', '')
            })

        df = pd.DataFrame(data)
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Accessory Items', index=False)
        output.seek(0)
        return send_file(output, download_name='accessory_items_details.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        print(f"Error generating accessory items Excel: {e}")
        return jsonify({'error': str(e)}), 500

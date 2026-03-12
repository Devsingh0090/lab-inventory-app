# --- Chemical Category API Blueprint ---
from flask import Blueprint, jsonify, request, session, send_file
from models import db, ChemicalCategory
from functools import wraps
from datetime import datetime
import pandas as pd
from io import BytesIO
import os

chemical_categories_api = Blueprint('chemical_categories_api', __name__)

# Example login_required (replace with your real one if available)
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return jsonify({'success': False, 'message': 'Login required'}), 401
        return f(*args, **kwargs)
    return decorated_function

@chemical_categories_api.route('/equipment_system/api/chemical_categories', methods=['GET'])
def get_chemical_categories():
    try:
        chemical_name = request.args.get('chemical_name')
        query = ChemicalCategory.query.filter(
            (ChemicalCategory.operation != 'delete') | 
            (ChemicalCategory.operation == None)
        )
        
        if chemical_name:
            query = query.filter(ChemicalCategory.chemical_name == chemical_name)
            
        # Build explicit response to ensure metadata fields are always present
        categories = query.order_by(ChemicalCategory.id).all()
        result = []
        for cat in categories:
            result.append({
                'id': getattr(cat, 'id', None),
                'chemical_name': getattr(cat, 'chemical_name', None),
                'category': getattr(cat, 'category', None),
                'Types': getattr(cat, 'Types', None),
                'logged_user': getattr(cat, 'logged_user', None),
                'operation': getattr(cat, 'operation', None),
                'log_time': getattr(cat.log_time, 'isoformat', lambda: None)() if getattr(cat, 'log_time', None) else None
            })
        return jsonify(result)
    except Exception as e:
        import traceback
        print('Error getting chemical categories:', e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@chemical_categories_api.route('/equipment_system/api/chemical_categories/<string:cat_id>', methods=['DELETE'])
@login_required
def delete_chemical_category(cat_id):
    try:
        cat = ChemicalCategory.query.get(cat_id)
        if not cat:
            return jsonify({'success': False, 'message': 'Category not found.'}), 404
        # Soft delete: set operation, logged_user, log_time
        cat.operation = 'delete'
        # Store operator_id (username-style id) in logged_user, like add/edit
        operator_id = session.get('operator_id')
        if operator_id:
            cat.logged_user = operator_id
        else:
            cat.logged_user = str(session.get('user_id', 'unknown'))
        from datetime import datetime
        cat.log_time = datetime.utcnow()
        db.session.commit()
        return jsonify({'success': True, 'message': 'Category marked as deleted.'})
    except Exception as e:
        import traceback
        print('Error soft-deleting chemical category:', e)
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'Failed to delete category. {str(e)}'}), 500
@chemical_categories_api.route('/equipment_system/api/chemical_names', methods=['GET'])
def get_chemical_names():
    try:
        # Only fetch non-deleted chemical names
        names = db.session.query(ChemicalCategory.chemical_name).filter(
            (ChemicalCategory.operation != 'delete') | (ChemicalCategory.operation == None)
        ).distinct().all()
        name_list = [n[0] for n in names if n[0]]
        return jsonify(name_list)
    except Exception as e:
        import traceback
        print('Error getting chemical names:', e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@chemical_categories_api.route('/equipment_system/api/chemical_categories/download-excel', methods=['GET'])
def download_chemical_categories_excel():
    try:
        categories = ChemicalCategory.query.filter(
            (ChemicalCategory.operation != 'delete') | (ChemicalCategory.operation == None)
        ).all()
        data = []
        for cat in categories:
            data.append({
                'Chemical Name': cat.chemical_name,
                'Category': cat.category,
                'Types': cat.Types
            })
        
        df = pd.DataFrame(data)
        output = BytesIO()
        
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Chemical Categories', index=False)
        
        output.seek(0)
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name='chemical_categories_data.xlsx'
        )
    except Exception as e:
        import traceback
        print('Error downloading chemical categories:', e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@chemical_categories_api.route('/equipment_system/api/chemical_categories/upload-excel', methods=['POST'])
def upload_chemical_categories_excel():
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        if not file.filename.lower().endswith(('.xlsx', '.xls')):
            return jsonify({'error': 'Please upload an Excel file (.xlsx or .xls)'}), 400

        ext = os.path.splitext(file.filename)[1].lower()
        # Read file into DataFrame, with helpful error messages when dependencies missing
        if ext == '.xls':
            try:
                import pyexcel
                import pyexcel_xls
            except ImportError:
                return jsonify({'error': "Reading .xls files requires 'pyexcel' and 'pyexcel-xls'. Please install (pip install pyexcel pyexcel-xls) or upload a .xlsx file."}), 400
            try:
                file.stream.seek(0)
                content = file.read()
                records = list(pyexcel.get_records(file_type='xls', file_content=content))
                if not records:
                    return jsonify({'error': 'No data found in the .xls file.'}), 400
                df = pd.DataFrame(records)
            except Exception as e:
                return jsonify({'error': f"Failed to read .xls file: {str(e)}. Try converting to .xlsx format."}), 400
        else:
            try:
                # Ensure openpyxl is installed; provide clear guidance if not
                try:
                    import openpyxl  # noqa: F401
                except ImportError:
                    return jsonify({'error': "Reading .xlsx files requires 'openpyxl'. Please install (pip install openpyxl) and restart the server."}), 400
                file.stream.seek(0)
                df = pd.read_excel(file, engine='openpyxl')
            except Exception as e:
                return jsonify({'error': f"Failed to read .xlsx file: {str(e)}. Ensure the file is a valid .xlsx file."}), 400

        # Normalize column names (strip whitespace, case-insensitive) and map to canonical names
        df.columns = [str(c).strip() for c in df.columns]
        
        # Debug: log the actual columns found in Excel
        print(f"DEBUG: Columns found in Excel file: {list(df.columns)}")
        
        # Create a normalized lookup: strip spaces, lowercase, remove special chars for flexible matching
        def normalize_key(s):
            if not s:
                return ''
            # lowercase, strip, remove underscores/spaces/dashes
            return str(s).lower().strip().replace('_', '').replace('-', '').replace(' ', '')
        
        col_normalized_map = {normalize_key(c): c for c in df.columns}
        
        # helper to find a column by several possible names (flexible matching)
        def find_col(variants):
            for variant in variants:
                normalized_variant = normalize_key(variant)
                if normalized_variant in col_normalized_map:
                    return col_normalized_map[normalized_variant]
            return None

        required_columns = {
            'Chemical Name': ['chemical name', 'chemical_name', 'chemicalname', 'chemical', 'name', 'chemicals'],
            'Category': ['category', 'categories', 'cat', 'category name', 'categoryname'],
            'Types': ['types', 'type', 'kind', 'form', 'state']
        }

        rename_map = {}
        missing = []
        for canon, variants in required_columns.items():
            found = find_col(variants)
            if not found:
                missing.append(canon)
            else:
                if found != canon:
                    rename_map[found] = canon

        if missing:
            actual_cols = ', '.join([f'"{c}"' for c in df.columns])
            return jsonify({'error': f'Missing required columns: {", ".join(missing)}. Found columns: {actual_cols}. Please ensure your Excel has columns named "Chemical Name", "Category", and "Types" (flexible matching, case-insensitive).'}), 400

        if rename_map:
            df = df.rename(columns=rename_map)
        
        added_count = 0
        updated_count = 0
        errors = []
        
        for index, row in df.iterrows():
            try:
                # Skip blank rows or rows with NaN values
                if row.isnull().all() or (row['Chemical Name'] is None or (isinstance(row['Chemical Name'], str) and not row['Chemical Name'].strip())):
                    continue
                
                # Validate required fields
                row_errors = []
                for field in required_columns:
                    if pd.isna(row[field]) or row[field] is None or (isinstance(row[field], str) and not row[field].strip()):
                        row_errors.append(f"Missing value for '{field}'")
                
                # Validate Types field (must be Solid, Liquid, or Gas)
                if not row_errors:
                    types_value = str(row['Types']).strip()
                    if types_value not in ['Solid', 'Liquid', 'Gas']:
                        row_errors.append(f"Invalid Types value '{types_value}'. Must be Solid, Liquid, or Gas")
                
                if row_errors:
                    errors.append(f"Row {index + 2}: {', '.join(row_errors)}")
                    continue
                
                # Check if category exists (by chemical_name and category combination)
                chemical_name = str(row['Chemical Name']).strip()
                category = str(row['Category']).strip()
                types = str(row['Types']).strip()
                
                existing_category = ChemicalCategory.query.filter_by(
                    chemical_name=chemical_name,
                    category=category
                ).filter(
                    (ChemicalCategory.operation != 'delete') | (ChemicalCategory.operation == None)
                ).first()
                
                session_operator_id = session.get('operator_id')
                
                if existing_category:
                    # Check for actual changes before counting as update
                    has_changes = False
                    if existing_category.Types != types:
                        existing_category.Types = types
                        has_changes = True
                    
                    # Only count if there were actual changes
                    if has_changes:
                        existing_category.logged_user = session_operator_id
                        existing_category.operation = 'Update'
                        existing_category.log_time = datetime.utcnow()
                        updated_count += 1
                else:
                    # Generate custom ID like CAC01, CAC02, ... (same as manual add)
                    last = ChemicalCategory.query.order_by(ChemicalCategory.id.desc()).first()
                    if last and last.id.startswith('CAC'):
                        last_num = int(last.id[3:])
                        new_num = last_num + 1
                    else:
                        new_num = 1
                    new_id = f"CAC{new_num:02d}"
                    
                    # Create new category with CAC format ID
                    new_category = ChemicalCategory(
                        id=new_id,
                        chemical_name=chemical_name,
                        category=category,
                        Types=types,
                        logged_user=session_operator_id,
                        operation='Add',
                        log_time=datetime.utcnow()
                    )
                    db.session.add(new_category)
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
        import traceback
        print('Error uploading chemical categories:', e)
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

from flask import Blueprint, request, jsonify, session
from models import db, Floor, Location, Building, Department
from sqlalchemy.exc import IntegrityError
from datetime import datetime
from functools import wraps

floor_api = Blueprint('floor_api', __name__)

# Helper to generate Floor ID like FLR01, FLR02...
def generate_floor_id():
    last = Floor.query.order_by(Floor.id.desc()).first()
    if last and last.id.startswith('FLR'):
        try:
            num = int(last.id[3:]) + 1
        except Exception:
            num = 1
    else:
        num = 1
    return f"FLR{num:02d}"

# Login required decorator (use session like other modules)
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('logged_in'):
            return jsonify({'error': 'Authentication required'}), 401
        return f(*args, **kwargs)
    return wrapper

# List floors (exclude soft-deleted)
# Use a distinct endpoint to avoid conflict with department API's /equipment_system/api/floors
@floor_api.route('/equipment_system/api/floor_master/floors', methods=['GET'])
@login_required
def list_floors():
    floors = Floor.query.filter(Floor.operation != 'delete').order_by(Floor.datetime.desc()).all()
    return jsonify([f.to_dict() for f in floors])

# Get one floor
@floor_api.route('/api/floor/<fid>', methods=['GET'])
@login_required
def get_floor(fid):
    floor = Floor.query.get(fid)
    if not floor:
        return jsonify({'success': False, 'message': 'Floor not found.'}), 404
    return jsonify({'success': True, 'floor': floor.to_dict()})

# Create floor
@floor_api.route('/api/floor', methods=['POST'])
@login_required
def create_floor():
    data = request.get_json()
    try:
        new_id = generate_floor_id()
        floor = Floor(
            id=new_id,
            location_id=data.get('location_id'),
            building_id=data.get('building_id'),
            department_id=data.get('department_id'),
            floor_name=data.get('floor_name'),
            logged_user=session.get('operator_id', 'Unknown'),
            datetime=datetime.now(),
            operation='Add'
        )
        db.session.add(floor)
        db.session.commit()
        return jsonify({'success': True, 'id': new_id}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Duplicate or invalid data.'}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

# Update floor
@floor_api.route('/api/floor/<fid>', methods=['PUT'])
@login_required
def update_floor(fid):
    data = request.get_json()
    floor = Floor.query.get(fid)
    if not floor:
        return jsonify({'success': False, 'message': 'Floor not found.'}), 404
    try:
        floor.location_id = data.get('location_id')
        floor.building_id = data.get('building_id')
        floor.department_id = data.get('department_id')
        floor.floor_name = data.get('floor_name')
        floor.logged_user = session.get('operator_id', 'Unknown')
        floor.datetime = datetime.now()
        floor.operation = 'Edit'
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

# Soft delete floor
@floor_api.route('/api/floor/<fid>', methods=['DELETE'])
@login_required
def delete_floor(fid):
    floor = Floor.query.get(fid)
    if not floor:
        return jsonify({'success': False, 'message': 'Floor not found.'}), 404
    try:
        floor.operation = 'delete'
        floor.logged_user = session.get('operator_id', 'Unknown')
        floor.datetime = datetime.now()
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

# Dropdown helper: floors by department
@floor_api.route('/equipment_system/api/floors_by_department', methods=['GET'])
@login_required
def floors_by_department():
    dept_id = request.args.get('department_id')
    if not dept_id:
        return jsonify([])
    # Filter by department and exclude soft-deleted, then get unique floor names
    floors = Floor.query.filter_by(department_id=dept_id).filter(Floor.operation != 'delete').all()
    # Use a set to track unique floor names and preserve order
    seen = set()
    unique_floors = []
    for f in floors:
        if f.floor_name and f.floor_name not in seen:
            seen.add(f.floor_name)
            unique_floors.append({'value': f.floor_name, 'label': f.floor_name})
    return jsonify(unique_floors)

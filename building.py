
from flask import Blueprint, request, jsonify, session
from models import db, Building, Location
from datetime import datetime


building_api = Blueprint('building_api', __name__)

# Endpoint to get buildings filtered by location id (for dropdown)
@building_api.route('/equipment_system/api/buildings', methods=['GET'])
def get_buildings():
    location_id = request.args.get('location_name') or request.args.get('location_id')
    if location_id:
        buildings = Building.query.filter(Building.location_id == location_id, Building.operation != 'delete').all()
        return jsonify([{'id': b.id, 'building_name': b.building_name} for b in buildings])
    else:
        buildings = Building.query.filter(Building.operation != 'delete').all()
        return jsonify([b.to_dict() for b in buildings])



# Add new building
@building_api.route('/equipment_system/api/buildings', methods=['POST'])
def add_building():
    data = request.get_json()
    location_id = data.get('location_id')
    building_name = data.get('building_name')
    logged_user = session.get('operator_id') or session.get('user_id') or None
    operation = 'Add'
    if not location_id or not building_name:
        return jsonify({'error': 'Location and Building Name required'}), 400
    # Generate next BLD id
    last_building = Building.query.order_by(Building.id.desc()).first()
    if last_building and last_building.id.startswith('BLD'):
        try:
            last_num = int(last_building.id[3:])
        except Exception:
            last_num = 0
    else:
        last_num = 0
    new_id = f"BLD{last_num+1:02d}"
    building = Building(
        id=new_id,
        location_id=location_id,
        building_name=building_name,
        logged_user=logged_user,
        operation=operation,
        created_at=datetime.now()
    )
    db.session.add(building)
    db.session.commit()
    return jsonify(building.to_dict())

# Update building
@building_api.route('/equipment_system/api/buildings/<string:building_id>', methods=['PUT'])
def update_building(building_id):
    building = Building.query.get(building_id)
    if not building:
        return jsonify({'error': 'Building not found'}), 404
    data = request.get_json()
    building.building_name = data.get('building_name', building.building_name)
    building.location_id = data.get('location_id', building.location_id)
    building.logged_user = session.get('operator_id') or session.get('user_id') or None
    building.operation = 'Update'
    building.created_at = datetime.now()
    db.session.commit()
    return jsonify(building.to_dict())

# Delete building
@building_api.route('/equipment_system/api/buildings/<string:building_id>', methods=['DELETE'])
def delete_building(building_id):
    building = Building.query.get(building_id)
    if not building:
        return jsonify({'error': 'Building not found'}), 404
    # Soft delete: set operation to 'delete', update logged_user and created_at
    building.operation = 'delete'
    building.logged_user = session.get('operator_id') or session.get('user_id') or None
    building.created_at = datetime.now()
    db.session.commit()
    return jsonify({'success': True, 'message': 'Building deleted successfully.'})

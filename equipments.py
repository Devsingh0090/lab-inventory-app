

from flask import Blueprint, request, jsonify, session, send_file
from werkzeug.utils import secure_filename
import io
import pandas as pd
from models import db, Equipment, Location, Building, Department, EquipmentImage, EquipmentRate
from datetime import datetime
from models import Vendor
import json
import os
import uuid

equipments_bp = Blueprint('equipments_bp', __name__)

# GET all equipments, POST new equipment
@equipments_bp.route('/equipment_system/api/equipments', methods=['GET', 'POST'])
def api_equipments():
	if request.method == 'GET':
		equipments = Equipment.query.filter(Equipment.operation != 'delete').order_by(Equipment.insert_datetime.desc()).all()
		return jsonify([eq.to_dict() for eq in equipments])
	elif request.method == 'POST':
			data = request.get_json()
			# Generate next equipment ID (e.g., EQ01, EQ02, ...)
			last_eq = Equipment.query.order_by(Equipment.id.desc()).first()
			if last_eq and last_eq.id.startswith('EQ'):
				try:
					last_num = int(last_eq.id[2:])
				except Exception:
					last_num = 0
			else:
				last_num = 0
			new_id = f"EQ{last_num+1:02d}"
			# Resolve names for location/building/department if ids are provided
			loc_val = data.get('location')
			bld_val = data.get('building')
			dept_val = data.get('department')
			location_name = loc_val
			building_name = bld_val
			department_name = dept_val
			try:
				if loc_val:
					loc = Location.query.get(loc_val)
					if loc:
						location_name = loc.location_name
				if bld_val:
					bld = Building.query.get(bld_val)
					if bld:
						building_name = bld.building_name
				if dept_val:
					dept = Department.query.get(dept_val)
					if dept:
						department_name = dept.department
			except Exception:
				# fallback to raw values if lookup fails
				pass
			eq = Equipment(
				id=new_id,
				equipment_name=data.get('equipment_name'),
				serial_number=data.get('serial_number'),
				vendor_name=data.get('vendor_name'),
				purchase_date=data.get('purchase_date'),
				price=data.get('price'),
				building=building_name,
				dept_floor=data.get('dept_floor'),
				department=department_name,
				location=location_name,
				room_lab=data.get('room_lab'),
				maintenance_type=data.get('maintenance_type'),
				maintenance_frequency=data.get('maintenance_frequency'),
				maintenance_start_date=data.get('maintenance_start_date'),
				maintenance_dates=json.dumps(data.get('maintenance_dates')) if data.get('maintenance_dates') else None,
				# persist new frontend fields if provided

				installation_date=data.get('installation_date'),
				invoice_no=data.get('invoice_no'),
				warranty=data.get('warranty'),
				cgst=(float(data.get('cgst')) if data.get('cgst') not in (None, '') else None),
				sgst=(float(data.get('sgst')) if data.get('sgst') not in (None, '') else None),
				logged_user=session.get('operator_id') or session.get('user_id'),
				operation='Add',
				qr_code=None
			)
			# Optionally set manual_count if model supports it
			if hasattr(eq, 'manual_count'):
				try:
					mc = data.get('manual_count')
					if mc is not None and str(mc).strip() != '':
						eq.manual_count = int(mc)
				except Exception:
					# ignore parse errors and leave as None
					pass
			# Optionally set model_no if the model supports it (avoids immediate DB migrations)
			if hasattr(eq, 'model_no'):
				eq.model_no = data.get('model_no')
			db.session.add(eq)
			db.session.commit()
			# Generate QR code data as comma-separated string of all fields
			# Prepare maintenance_dates string for QR code - avoid using whole JSON string
			maintenance_dates_str = ""
			if eq.maintenance_dates:
				try:
					if isinstance(eq.maintenance_dates, str):
						dates_data = json.loads(eq.maintenance_dates)
						if dates_data and len(dates_data) > 0:
							maintenance_dates_str = dates_data[0]  # Just use first date for QR
				except:
					maintenance_dates_str = "error-parsing"
			model_no_str = getattr(eq, 'model_no', '') or ''
			# Include manual_count in QR payload (if present)
			manual_str = str(getattr(eq, 'manual_count', '') or '')
			qr_data = f"{eq.id},{eq.equipment_name},{eq.serial_number},{model_no_str},{eq.location},{eq.building},{eq.department},{eq.dept_floor},{eq.room_lab},{eq.vendor_name},{eq.purchase_date},{eq.price},{eq.warranty},{manual_str},{eq.maintenance_type},{eq.maintenance_frequency},{eq.maintenance_start_date},{maintenance_dates_str},{eq.installation_date or ''},{eq.invoice_no or ''}"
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
			eq.qr_code = buffer.getvalue()  # Store as BLOB
			db.session.commit()
			return jsonify(eq.to_dict()), 201

# PUT update, DELETE equipment by id
@equipments_bp.route('/equipment_system/api/equipments/<eq_id>', methods=['PUT', 'DELETE'])
def update_delete_equipment(eq_id):
	eq = Equipment.query.get(eq_id)
	if not eq:
		return jsonify({'error': 'Equipment not found'}), 404
	if request.method == 'PUT':
		data = request.get_json()
		# Resolve names for location/building/department if ids are provided in update
		if 'location' in data:
			try:
				loc = Location.query.get(data.get('location'))
				if loc:
					data['location'] = loc.location_name
			except Exception:
				pass
		if 'building' in data:
			try:
				bld = Building.query.get(data.get('building'))
				if bld:
					data['building'] = bld.building_name
			except Exception:
				pass
		if 'department' in data:
			try:
				dept = Department.query.get(data.get('department'))
				if dept:
					data['department'] = dept.department
			except Exception:
				pass
		if 'equipment_name' in data:
			eq.equipment_name = data['equipment_name']
		if 'serial_number' in data:
			eq.serial_number = data['serial_number']
		if 'vendor_name' in data:
			eq.vendor_name = data['vendor_name']
		if 'purchase_date' in data:
			eq.purchase_date = data['purchase_date']
		if 'price' in data:
			eq.price = data['price']
		if 'maintenance_type' in data:
			eq.maintenance_type = data['maintenance_type']
		if 'maintenance_frequency' in data:
			eq.maintenance_frequency = data['maintenance_frequency']
		if 'installation_date' in data:
			eq.installation_date = data.get('installation_date')
		if 'invoice_no' in data:
			eq.invoice_no = data.get('invoice_no')
		if 'maintenance_start_date' in data:
			eq.maintenance_start_date = data['maintenance_start_date']
		# cgst/sgst update if provided
		if 'cgst' in data:
			try:
				eq.cgst = float(data.get('cgst')) if data.get('cgst') not in (None, '') else None
			except Exception:
				pass
		if 'sgst' in data:
			try:
				eq.sgst = float(data.get('sgst')) if data.get('sgst') not in (None, '') else None
			except Exception:
				pass
		if 'maintenance_dates' in data:
			eq.maintenance_dates = json.dumps(data['maintenance_dates']) if data['maintenance_dates'] else None
		if 'warranty' in data:
			eq.warranty = data['warranty']

		# Update manual count if present (separate from warranty)
		if 'manual_count' in data and hasattr(eq, 'manual_count'):
			try:
				mc = data.get('manual_count')
				if mc is None or str(mc).strip() == '':
					eq.manual_count = None
				else:
					eq.manual_count = int(mc)
			except Exception:
				# ignore bad values
				pass
		# Optionally update model_no if present on the model
		if 'model_no' in data and hasattr(eq, 'model_no'):
			eq.model_no = data['model_no']
		eq.logged_user = session.get('operator_id') or session.get('user_id') or eq.logged_user
		eq.operation = 'Update'
		eq.insert_datetime = datetime.now()
		# Update QR code data as comma-separated string of all fields
		# Prepare maintenance_dates string for QR code - avoid using whole JSON string
		# Prepare maintenance_dates_str for QR code (use first date if available)
		maintenance_dates_str = ""
		try:
			if eq.maintenance_dates:
				if isinstance(eq.maintenance_dates, str):
					dates_data = json.loads(eq.maintenance_dates)
					if dates_data and len(dates_data) > 0:
						maintenance_dates_str = dates_data[0]
				elif isinstance(eq.maintenance_dates, list) and len(eq.maintenance_dates) > 0:
					maintenance_dates_str = eq.maintenance_dates[0]
		except Exception:
			maintenance_dates_str = "error-parsing"
		# Exclude guarantee from QR payload (field removed from UI)
		model_no_str = getattr(eq, 'model_no', '') or ''
		manual_str = str(getattr(eq, 'manual_count', '') or '')
		qr_data = f"{eq.id},{eq.equipment_name},{eq.serial_number},{model_no_str},{eq.location},{eq.building},{eq.department},{eq.dept_floor},{eq.room_lab},{eq.vendor_name},{eq.purchase_date},{eq.price},{eq.warranty},{manual_str},{eq.maintenance_type},{eq.maintenance_frequency},{eq.maintenance_start_date},{maintenance_dates_str},{eq.installation_date or ''},{eq.invoice_no or ''}"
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
		eq.qr_code = buffer.getvalue()  # Store as BLOB
		db.session.commit()
		return jsonify(eq.to_dict())
	elif request.method == 'DELETE':
		# Soft delete: set operation, logged_user, insert_datetime
		eq.operation = 'delete'
		operator_id = session.get('operator_id') or session.get('user_id')
		eq.logged_user = operator_id
		eq.insert_datetime = datetime.now()
		db.session.commit()
		return jsonify({'success': True, 'message': 'Equipment marked as deleted.'})

# API to get all vendor names for dropdown
@equipments_bp.route('/equipment_system/api/vendor_names', methods=['GET'])
def get_vendor_names():
	vendors = Vendor.query.filter(Vendor.operation != 'delete').all()
	return jsonify([{'id': v.id, 'vendor_name': v.vendorName, 'operation': v.operation} for v in vendors])


# Route to download all equipments as an Excel file
@equipments_bp.route('/equipment_system/api/equipments/download-excel', methods=['GET'])
def download_equipments_excel():
	equipments = Equipment.query.all()
	data = [eq.to_dict() for eq in equipments]
	if not data:
		# create empty dataframe with reasonable columns
		cols = ['id', 'equipment_code', 'equipment_name', 'serial_number', 'model_no', 'location', 'building', 'department', 'dept_floor', 'room_lab', 'vendor_name', 'purchase_date', 'price', 'warranty', 'manual_count', 'maintenance_type', 'maintenance_frequency', 'maintenance_start_date', 'maintenance_dates', 'installation_date', 'invoice_no', 'logged_user', 'insert_datetime', 'operation']
		df = pd.DataFrame(columns=cols)
	else:
		df = pd.DataFrame(data)
		if 'qr_code' in df.columns:
			df = df.drop(columns=['qr_code'])

	# Rename columns to user-friendly names
	col_map = {
		'id': 'ID',
		'equipment_code': 'Equipment Code',
		'equipment_name': 'Equipment Name',
		'serial_number': 'Serial Number',
		'model_no': 'Model No',
		'location': 'Location',
		'building': 'Building',
		'department': 'Department',
		'dept_floor': 'Floor',
		'room_lab': 'Room No./Lab',
		'vendor_name': 'Vendor Name',
		'purchase_date': 'Purchase Date',
		'price': 'Price',
		'warranty': 'Warranty',
		'manual_count': 'Manuals',
		'maintenance_type': 'Maintenance Type',
		'maintenance_frequency': 'Maintenance Frequency',
		'maintenance_start_date': 'Start Date',
		'maintenance_dates': 'Maintenance Dates',
		'installation_date': 'Installation Date',
		'invoice_no': 'Invoice No',
		'logged_user': 'Logged User',
		'insert_datetime': 'Date/Time',
		'operation': 'Operation'
	}
	df = df.rename(columns=col_map)

	output = io.BytesIO()
	with pd.ExcelWriter(output, engine='openpyxl') as writer:
		df.to_excel(writer, index=False, sheet_name='Equipments')
	output.seek(0)
	return send_file(
		output,
		mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
		as_attachment=True,
		download_name='equipments.xlsx'
	)


# Simple image upload/list API for equipment images
@equipments_bp.route('/equipment_system/api/equipment_images', methods=['GET', 'POST'])
def equipment_images_api():
	# Directory to store uploaded images (under static so Flask can serve them)
	base_dir = os.path.dirname(os.path.dirname(__file__))
	image_dir = os.path.join(base_dir, 'static', 'uploads', 'equipment_images')
	os.makedirs(image_dir, exist_ok=True)

	if request.method == 'GET':
		equipment_id = request.args.get('equipment_id')
		query = EquipmentImage.query
		if equipment_id:
			query = query.filter(EquipmentImage.equipment_id == equipment_id)
		imgs = query.order_by(EquipmentImage.uploaded_at.desc()).all()
		out = []
		for img in imgs:
			rec = img.to_dict()
			rec['file_url'] = f"/equipment_system/static/uploads/equipment_images/{img.filename}"
			try:
				eq = Equipment.query.get(img.equipment_id)
				if eq:
					rec['equipment_name'] = eq.equipment_name
			except Exception:
				pass
			out.append(rec)
		return jsonify(out)

	# POST: accept multipart/form-data with fields: equipment_id, description, file
	if request.method == 'POST':
		equipment_id = request.form.get('equipment_id')
		description = request.form.get('description')
		uploaded_by = session.get('operator_id') or session.get('user_id')
		file = request.files.get('file')
		if not equipment_id:
			return jsonify({'error': 'equipment_id is required'}), 400
		if not file:
			return jsonify({'error': 'file is required'}), 400

		# Prevent creating multiple images for the same equipment via POST
		existing = EquipmentImage.query.filter(EquipmentImage.equipment_id == equipment_id).first()
		if existing:
			return jsonify({'error': 'An image for this equipment already exists. Edit the existing image instead.'}), 400

		# build safe filename
		orig = secure_filename(file.filename or 'upload')
		ext = os.path.splitext(orig)[1]
		fname = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex}{ext}"
		save_path = os.path.join(image_dir, fname)
		try:
			file.save(save_path)
		except Exception as e:
			return jsonify({'error': 'failed to save file', 'detail': str(e)}), 500

		# create DB record: generate a uuid token and store in `uuid` column; DB will assign int PK
		new_uuid = uuid.uuid4().hex
		ei = EquipmentImage(uuid=new_uuid, equipment_id=equipment_id, filename=fname, description=description, uploaded_by=uploaded_by)
		try:
			db.session.add(ei)
			db.session.commit()
		except Exception as e:
			db.session.rollback()
			return jsonify({'error': 'db error', 'detail': str(e)}), 500

		rec = ei.to_dict()
		# keep backward-compatible 'id' field as uuid (to match previous client expectations)
		rec['file_url'] = f"/equipment_system/static/uploads/equipment_images/{fname}"
		try:
			eq = Equipment.query.get(equipment_id)
			if eq:
				rec['equipment_name'] = eq.equipment_name
		except Exception:
			pass

		return jsonify(rec), 201



# Edit or delete a single equipment image record
@equipments_bp.route('/equipment_system/api/equipment_images/<img_id>', methods=['PUT', 'DELETE'])
def equipment_image_modify(img_id):
	base_dir = os.path.dirname(os.path.dirname(__file__))
	image_dir = os.path.join(base_dir, 'static', 'uploads', 'equipment_images')

	# Accept either numeric PK or UUID string for img_id
	ei = None
	try:
		# try numeric PK
		pk = int(img_id)
		ei = EquipmentImage.query.get(pk)
	except Exception:
		# fallback to uuid lookup
		ei = EquipmentImage.query.filter(EquipmentImage.uuid == img_id).first()
	if not ei:
		return jsonify({'error': 'image not found'}), 404

	if request.method == 'DELETE':
		# remove file if exists
		try:
			path = os.path.join(image_dir, ei.filename)
			if os.path.exists(path):
				os.remove(path)
		except Exception:
			pass
		try:
			db.session.delete(ei)
			db.session.commit()
		except Exception as e:
			db.session.rollback()
			return jsonify({'error': 'db error', 'detail': str(e)}), 500
		return jsonify({'success': True})

	if request.method == 'PUT':
		# support multipart/form-data or application/json
		if request.content_type and request.content_type.startswith('multipart/'):
			description = request.form.get('description')
			set_home = request.form.get('set_home')
			file = request.files.get('file')
		else:
			body = request.get_json(silent=True) or {}
			description = body.get('description')
			set_home = body.get('set_home')
			file = None

		if description is not None:
			ei.description = description

		if file:
			try:
				old = os.path.join(image_dir, ei.filename)
				if os.path.exists(old):
					os.remove(old)
			except Exception:
				pass
			orig = secure_filename(file.filename or 'upload')
			ext = os.path.splitext(orig)[1]
			fname = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex}{ext}"
			try:
				file.save(os.path.join(image_dir, fname))
				ei.filename = fname
			except Exception:
				pass

		if set_home is not None:
			val = True if str(set_home).lower() in ('1', 'true', 'yes') else False
			# unset others for same equipment
			try:
				others = EquipmentImage.query.filter(EquipmentImage.equipment_id == ei.equipment_id).all()
				for o in others:
					o.home = False
				ei.home = val
			except Exception:
				pass

		try:
			db.session.add(ei)
			db.session.commit()
		except Exception as e:
			db.session.rollback()
			return jsonify({'error': 'db error', 'detail': str(e)}), 500

		rec = ei.to_dict()
		rec['file_url'] = f"/equipment_system/static/uploads/equipment_images/{ei.filename}"
		try:
			eq = Equipment.query.get(ei.equipment_id)
			if eq:
				rec['equipment_name'] = eq.equipment_name
		except Exception:
			pass
		return jsonify(rec)


# Equipment Rates API
@equipments_bp.route('/equipment_system/api/equipment_rates', methods=['GET', 'POST'])
def equipment_rates_api():
	if request.method == 'GET':
		equipment_id = request.args.get('equipment_id')
		query = EquipmentRate.query
		if equipment_id:
			query = query.filter(EquipmentRate.equipment_id == equipment_id)
		rates = query.order_by(EquipmentRate.id.asc()).all()
		out = [r.to_dict() for r in rates]
		# attach equipment_name when possible
		for rec in out:
			try:
				eq = Equipment.query.get(rec.get('equipment_id'))
				if eq:
					rec['equipment_name'] = eq.equipment_name
			except Exception:
				pass
		return jsonify(out)

	if request.method == 'POST':
		body = request.get_json() or {}
		equipment_id = body.get('equipment_id')
		user_type = body.get('user_type')
		price = body.get('price')
		if not equipment_id or not user_type or price is None:
			return jsonify({'error': 'equipment_id, user_type and price are required'}), 400
		# prevent duplicate (same equipment_id + user_type)
		existing = EquipmentRate.query.filter(EquipmentRate.equipment_id == equipment_id, EquipmentRate.user_type.ilike(user_type)).first()
		if existing:
			return jsonify({'error': 'A rate for this equipment and user type already exists'}), 400
		try:
			rate = EquipmentRate(equipment_id=equipment_id, user_type=user_type, price=price, logged_user=session.get('operator_id') or session.get('user_id'), operation='Add')
			db.session.add(rate)
			db.session.commit()
			rec = rate.to_dict()
			try:
				eq = Equipment.query.get(equipment_id)
				if eq:
					rec['equipment_name'] = eq.equipment_name
			except Exception:
				pass
			return jsonify(rec), 201
		except Exception as e:
			db.session.rollback()
			return jsonify({'error': 'db error', 'detail': str(e)}), 500


@equipments_bp.route('/equipment_system/api/equipment_rates/<int:rate_id>', methods=['PUT', 'DELETE'])
def equipment_rate_modify(rate_id):
	rate = EquipmentRate.query.get(rate_id)
	if not rate:
		return jsonify({'error': 'rate not found'}), 404
	if request.method == 'DELETE':
		try:
			db.session.delete(rate)
			db.session.commit()
			return jsonify({'success': True})
		except Exception as e:
			db.session.rollback()
			return jsonify({'error': 'db error', 'detail': str(e)}), 500

	if request.method == 'PUT':
		body = request.get_json() or {}
		if 'user_type' in body:
			rate.user_type = body.get('user_type')
		if 'price' in body:
			rate.price = body.get('price')
		if 'equipment_id' in body:
			rate.equipment_id = body.get('equipment_id')
		# prevent duplicate combination after update
		try:
			check_eid = rate.equipment_id
			check_ut = rate.user_type
			dup = EquipmentRate.query.filter(EquipmentRate.equipment_id == check_eid, EquipmentRate.user_type.ilike(check_ut), EquipmentRate.id != rate.id).first()
			if dup:
				return jsonify({'error': 'Another rate with same equipment and user type exists'}), 400
		except Exception:
			pass
		rate.logged_user = session.get('operator_id') or session.get('user_id') or rate.logged_user
		rate.operation = 'Update'
		try:
			db.session.add(rate)
			db.session.commit()
			rec = rate.to_dict()
			try:
				eq = Equipment.query.get(rec.get('equipment_id'))
				if eq:
					rec['equipment_name'] = eq.equipment_name
			except Exception:
				pass
			return jsonify(rec)
		except Exception as e:
			db.session.rollback()
			return jsonify({'error': 'db error', 'detail': str(e)}), 500

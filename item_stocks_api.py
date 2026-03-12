


from flask import Blueprint, request, jsonify, session
from models import db
import datetime
import sys
import pymysql
from config import Config

def update_single_item_daily_stock(item_name, target_date=None):
    """
    Update daily stock record for a single item (similar to chemical daily stock).
    No unit conversion needed - all quantities are in pieces/units.
    """
    if target_date is None:
        target_date = datetime.date.today()
    elif isinstance(target_date, str):
        try:
            target_date = datetime.datetime.strptime(target_date, '%Y-%m-%d').date()
        except Exception:
            target_date = datetime.date.today()
    
    print(f"[UPDATE_ITEM_DAILY_STOCK] Starting for {item_name} on {target_date}", file=sys.stderr, flush=True)
    
    try:
        conn = pymysql.connect(
            host=Config.MYSQL_HOST,
            user=Config.MYSQL_USER,
            password=Config.MYSQL_PASSWORD,
            database=Config.MYSQL_DB,
            port=Config.MYSQL_PORT,
            cursorclass=pymysql.cursors.DictCursor
        )
        cur = conn.cursor()
        
        # Get accessory_type for this item
        cur.execute("SELECT accessory_type FROM item_stocks WHERE item_name=%s LIMIT 1", (item_name,))
        item_row = cur.fetchone()
        accessory_type = item_row.get('accessory_type') if item_row else None
        
        # Calculate Opening Stock = Previous day's closing stock
        opening = 0.0
        try:
            prev_date = target_date - datetime.timedelta(days=1)
            cur.execute(
                "SELECT closing_stock FROM item_daily_stocks WHERE item_name=%s AND date=%s",
                (item_name, prev_date.isoformat())
            )
            prev_row = cur.fetchone()
            if prev_row and prev_row.get('closing_stock') is not None:
                opening = float(prev_row.get('closing_stock'))
                print(f"[UPDATE_ITEM_DAILY_STOCK] Opening from previous day's closing: {opening}", file=sys.stderr, flush=True)
            else:
                # Fallback: calculate from all transactions before today
                cur.execute(
                    "SELECT total_qty, operation FROM item_stocks WHERE item_name=%s AND DATE(date_time) < %s",
                    (item_name, target_date.isoformat())
                )
                prior_rows = cur.fetchall()
                
                recv = iss = wast = 0.0
                RECV_KEYS = ('receive','add','inward','purchase','inbound')
                ISSUE_KEYS = ('issue','issued','out','consume')
                WASTE_KEYS = ('waste','wastage','discard','damaged')
                
                for pr in prior_rows:
                    try:
                        qty = float(pr.get('total_qty') or 0)
                    except Exception:
                        qty = 0.0
                    op = (pr.get('operation') or '').lower()
                    
                    if any(k in op for k in RECV_KEYS):
                        recv += qty
                    elif any(k in op for k in ISSUE_KEYS):
                        iss += qty
                    elif any(k in op for k in WASTE_KEYS):
                        wast += qty
                    else:
                        if qty > 0:
                            recv += qty
                # Also include any prior wastage records from item_wastage table
                try:
                    cur.execute("SELECT SUM(wastage_qty) as sum_w FROM item_wastage WHERE item_name=%s AND DATE(wastage_date) < %s", (item_name, target_date.isoformat()))
                    sw = cur.fetchone()
                    if sw and sw.get('sum_w') is not None:
                        try:
                            extra_w = float(sw.get('sum_w') or 0)
                            wast += extra_w
                            print(f"[UPDATE_ITEM_DAILY_STOCK] Included prior item_wastage sum: {extra_w}", file=sys.stderr, flush=True)
                        except Exception:
                            pass
                except Exception:
                    pass

                opening = recv - iss - wast
                print(f"[UPDATE_ITEM_DAILY_STOCK] Calculated opening from all previous transactions: {opening}", file=sys.stderr, flush=True)
        except Exception as e:
            print(f"[UPDATE_ITEM_DAILY_STOCK] Error calculating opening: {e}, defaulting to 0", file=sys.stderr, flush=True)
            opening = 0.0
        
        # Today's transactions
        cur.execute(
            "SELECT total_qty, operation FROM item_stocks WHERE item_name=%s AND DATE(date_time) = %s",
            (item_name, target_date.isoformat())
        )
        today_rows = cur.fetchall()
        
        received = issued = wastage = 0.0
        RECV_KEYS = ('receive','add','inward','purchase','inbound')
        ISSUE_KEYS = ('issue','issued','out','consume')
        WASTE_KEYS = ('waste','wastage','discard','damaged')
        
        print(f"[UPDATE_ITEM_DAILY_STOCK] Found {len(today_rows)} transactions for {item_name} on {target_date}", file=sys.stderr, flush=True)
        
        for tr in today_rows:
            try:
                qty = float(tr.get('total_qty') or 0)
            except Exception:
                qty = 0.0
            op = (tr.get('operation') or '').lower()
            
            print(f"[UPDATE_ITEM_DAILY_STOCK] Transaction: op='{op}', qty={qty}", file=sys.stderr, flush=True)
            
            if any(k in op for k in RECV_KEYS):
                received += qty
                print(f"[UPDATE_ITEM_DAILY_STOCK] ✅ Categorized as RECEIVED: {qty}", file=sys.stderr, flush=True)
            elif any(k in op for k in ISSUE_KEYS):
                issued += qty
                print(f"[UPDATE_ITEM_DAILY_STOCK] ✅ Categorized as ISSUED: {qty}", file=sys.stderr, flush=True)
            elif any(k in op for k in WASTE_KEYS):
                wastage += qty
                print(f"[UPDATE_ITEM_DAILY_STOCK] ✅ Categorized as WASTAGE: {qty}", file=sys.stderr, flush=True)
            else:
                if qty > 0:
                    received += qty
                    print(f"[UPDATE_ITEM_DAILY_STOCK] ⚠️ Uncategorized operation '{op}', defaulted to RECEIVED: {qty}", file=sys.stderr, flush=True)
        
        # Also include wastage entries from item_wastage table for today (these may be stored separately)
        try:
            cur.execute("SELECT SUM(wastage_qty) as sum_w FROM item_wastage WHERE item_name=%s AND DATE(wastage_date) = %s", (item_name, target_date.isoformat()))
            today_w = cur.fetchone()
            if today_w and today_w.get('sum_w') is not None:
                try:
                    extra_today_w = float(today_w.get('sum_w') or 0)
                    if extra_today_w:
                        wastage += extra_today_w
                        print(f"[UPDATE_ITEM_DAILY_STOCK] Included today item_wastage sum: {extra_today_w}", file=sys.stderr, flush=True)
                except Exception:
                    pass
        except Exception:
            pass
        
        # Calculate closing: Opening + Received - Issued - Wastage
        closing = opening + received - issued - wastage
        
        print(f"[UPDATE_ITEM_DAILY_STOCK] Formula: Closing({closing}) = Opening({opening}) + Received({received}) - Issued({issued}) - Wastage({wastage})", file=sys.stderr, flush=True)
        
        if closing < 0:
            print(f"[UPDATE_ITEM_DAILY_STOCK] WARNING: Closing stock negative for {item_name} on {target_date}: {closing}", file=sys.stderr, flush=True)
        
        # Upsert into item_daily_stocks
        sql = """
        INSERT INTO item_daily_stocks
        (date, accessory_type, item_name, opening_stock, received_stock, issued_stock, wastage_stock, closing_stock, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
        ON DUPLICATE KEY UPDATE
        accessory_type = VALUES(accessory_type),
        opening_stock = VALUES(opening_stock),
        received_stock = VALUES(received_stock),
        issued_stock = VALUES(issued_stock),
        wastage_stock = VALUES(wastage_stock),
        closing_stock = VALUES(closing_stock),
        created_at = NOW()
        """
        cur.execute(sql, (
            target_date.isoformat(),
            accessory_type,
            item_name,
            opening,
            received,
            issued,
            wastage,
            closing
        ))
        conn.commit()
        
        print(f"[UPDATE_ITEM_DAILY_STOCK] ✅ Daily stock updated: Opening={opening}, Received={received}, Issued={issued}, Wastage={wastage}, Closing={closing}", file=sys.stderr, flush=True)
        
    except Exception as e:
        print(f"[UPDATE_ITEM_DAILY_STOCK] ❌ Error: {e}", file=sys.stderr, flush=True)
        import traceback
        traceback.print_exc()
    finally:
        try:
            cur.close()
            conn.close()
        except Exception:
            pass

item_stocks_bp = Blueprint('item_stocks', __name__, url_prefix='/equipment_system')
    # Removed duplicate endpoint definitions

@item_stocks_bp.route('/item_stocks')
def item_stocks_page():
    from flask import render_template
    return render_template('item_stocks.html')

@item_stocks_bp.route('/api/item_daily_stocks', methods=['GET'])
def get_item_daily_stocks():
    """
    Get daily stock records for items.
    Query params:
    - item_name: filter by item name
    - date: filter by specific date (YYYY-MM-DD)
    """
    try:
        from models import ItemDailyStock
        
        query = ItemDailyStock.query
        
        # Filter by item_name if provided
        item_name = request.args.get('item_name')
        if item_name:
            query = query.filter_by(item_name=item_name)
        
        # Filter by date if provided
        date_str = request.args.get('date')
        if date_str:
            try:
                target_date = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
                query = query.filter_by(date=target_date)
            except Exception:
                pass
        
        # Order by date desc, then item_name
        records = query.order_by(ItemDailyStock.date.desc(), ItemDailyStock.item_name).all()
        
        return jsonify([r.to_dict() for r in records])
        
    except Exception as e:
        print(f"[ITEM_DAILY_STOCK API] Error: {e}", file=sys.stderr, flush=True)
        import traceback
        traceback.print_exc()
        return jsonify([])

@item_stocks_bp.route('/api/item_stocks', methods=['GET'])
def get_item_stocks():
    # Replace with actual DB query
    try:
        from models import ItemStock
        items = ItemStock.query.order_by(ItemStock.id.desc()).all()
        result = []
        for s in items:
            result.append({
                'id': s.id,
                'receipt_no': s.receipt_no,
                'accessory_type': s.accessory_type,
                'item_name': s.item_name,
                'vendor_id': getattr(s, 'vendor_id', None),
                'invoice_date': getattr(s, 'invoice_date').strftime('%Y-%m-%d') if getattr(s, 'invoice_date', None) else None,
                'total_qty': s.total_qty,
                'available_qty': s.available_qty,
                'date_time': s.date_time.strftime('%Y-%m-%d %H:%M:%S') if s.date_time else '',
                'logged_user': s.logged_user,
                'operation': s.operation
            })
        return jsonify(result)
    except Exception as e:
        return jsonify([])

@item_stocks_bp.route('/api/item_stocks', methods=['POST'])
def add_item_stock():
    data = request.get_json() or {}
    from models import ItemStock, ItemReturn
    try:
        # determine operator id/name to store in logged_user consistently
        logged_user_val = session.get('operator_id') or session.get('user_id') or session.get('user_name') or None
        # parse invoice_date string into date if provided
        inv_date = data.get('invoice_date')
        parsed_inv = None
        if inv_date:
            try:
                parsed_inv = datetime.datetime.strptime(inv_date, '%Y-%m-%d').date()
            except Exception:
                parsed_inv = None

        # If this is a Return operation, process against existing stock instead of creating a new row
        if str(data.get('operation') or '').lower() == 'return':
            # find matching stock by receipt_no, item_name, vendor_id and invoice_date
            try:
                match = ItemStock.query.filter_by(
                    receipt_no=(data.get('receipt_no') or None),
                    item_name=(data.get('item_name') or None),
                    vendor_id=(data.get('vendor_id') or None),
                    invoice_date=parsed_inv
                ).first()
            except Exception:
                match = None

            if not match:
                return jsonify({'error': 'No matching stock found for Return. Return not recorded.'}), 400

            try:
                returned_qty = float(data.get('returned_qty') or data.get('qty') or 0)
            except Exception:
                returned_qty = 0

            # determine available qty (fallback to total_qty if available missing)
            try:
                available = float(match.available_qty) if match.available_qty is not None else (float(match.total_qty) if match.total_qty is not None else 0)
            except Exception:
                available = 0

            if returned_qty <= 0:
                return jsonify({'error': 'Returned quantity must be greater than zero.'}), 400

            if returned_qty > available:
                return jsonify({'error': f'Return qty ({returned_qty}) exceeds available stock ({available}). Return not recorded.'}), 400

            # apply return: ONLY decrement available_qty, DO NOT change operation or logged_user of original stock
            try:
                match.available_qty = max(0.0, available - returned_qty)
                # DO NOT change match.operation - keep original operation (Add/Receive etc)
                # DO NOT change match.logged_user - keep original user who added the stock
                db.session.add(match)

                # Insert ItemReturn record - this is where we store the return operation with current logged user
                it_ret = ItemReturn(
                    invoice_no=(data.get('receipt_no') or None),
                    stock_id=match.id,
                    accessory_type=match.accessory_type,
                    item_name=match.item_name,
                    returned_qty=returned_qty,
                    vendor_id=(data.get('vendor_id') or None),
                    invoice_date=parsed_inv,
                    region=(data.get('region') or None),
                    logged_user=logged_user_val,
                    operation='Return'
                )
                db.session.add(it_ret)
                db.session.commit()
                
                print(f"[ITEM_RETURN] ✅ Return recorded: {returned_qty} units of {match.item_name}, logged_user={logged_user_val}", file=sys.stderr, flush=True)
                
                return jsonify({'success': True, 'message': 'Return recorded', 'return_id': it_ret.id}), 201
            except Exception as e:
                db.session.rollback()
                return jsonify({'error': str(e)}), 500

        # Normal Add / Create stock flow
        # available_qty is optional - if not provided, use None (for wastage entries)
        item = ItemStock(
            receipt_no=data.get('receipt_no'),
            accessory_type=data.get('accessory_type'),
            item_name=data.get('item_name'),
            vendor_id=data.get('vendor_id') or None,
            invoice_date=parsed_inv,
            total_qty=data.get('total_qty'),
            available_qty=data.get('available_qty') if 'available_qty' in data else None,
            date_time=datetime.datetime.utcnow(),
            logged_user=logged_user_val,
            operation=data.get('operation', 'Add')
        )
        db.session.add(item)
        db.session.commit()
        
        # Update daily stock for this item
        try:
            item_name = data.get('item_name')
            if item_name:
                update_single_item_daily_stock(item_name)
                print(f"[ITEM_STOCK] ✅ Updated daily stock for {item_name}", file=sys.stderr, flush=True)
        except Exception as daily_err:
            print(f"[ITEM_STOCK] ⚠️ Failed to update daily stock: {daily_err}", file=sys.stderr, flush=True)
        
        return jsonify({'success': True, 'id': item.id})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)})


@item_stocks_bp.route('/api/item_stocks/<int:stock_id>', methods=['PUT'])
def update_item_stock(stock_id):
    try:
        data = request.get_json() or {}
        from models import ItemStock
        stock = ItemStock.query.get(stock_id)
        if not stock:
            return jsonify({'error': 'Not found'}), 404
        # update allowed fields
        # capture previous available for wastage audit if needed
        prev_available = stock.available_qty if getattr(stock, 'available_qty', None) is not None else 0
        
        # Only allow receipt_no update if it's NOT a system-generated one (BOOKING- or WASTAGE-)
        if 'receipt_no' in data:
            current_receipt = stock.receipt_no or ''
            # Don't update if current receipt_no starts with BOOKING- or WASTAGE-
            if not current_receipt.startswith('BOOKING-') and not current_receipt.startswith('WASTAGE-'):
                stock.receipt_no = data.get('receipt_no')
        
        if 'accessory_type' in data: stock.accessory_type = data.get('accessory_type')
        if 'item_name' in data: stock.item_name = data.get('item_name')
        if 'vendor_id' in data: stock.vendor_id = data.get('vendor_id')
        if 'invoice_date' in data:
            try:
                # Accept YYYY-MM-DD string
                if data.get('invoice_date'):
                    stock.invoice_date = datetime.datetime.strptime(data.get('invoice_date'), '%Y-%m-%d').date()
                else:
                    stock.invoice_date = None
            except Exception:
                # leave unchanged on parse error
                pass
        if 'total_qty' in data:
            try: stock.total_qty = float(data.get('total_qty'))
            except: pass
        if 'available_qty' in data:
            try: stock.available_qty = float(data.get('available_qty'))
            except: pass
        # mark who updated
        stock.logged_user = session.get('operator_id') or session.get('user_id') or session.get('user_name') or stock.logged_user
        if 'operation' in data: stock.operation = data.get('operation')
        # If this update is a wastage record, create an audit row
        try:
            from models import ItemWastage
            import datetime as _dt
            if str(data.get('operation')).lower() == 'wastage':
                # Use the stock's available_qty after update as the source of truth
                try:
                    new_avail = float(stock.available_qty or 0)
                except Exception:
                    new_avail = 0
                wastage_qty = (prev_available or 0) - (new_avail or 0)
                if wastage_qty > 0:
                    # determine wastage date: prefer provided date_time, else UTC now
                    wdate = None
                    try:
                        dtstr = data.get('date_time') or data.get('wastage_date') or None
                        if dtstr:
                            try:
                                wdate = _dt.datetime.strptime(dtstr, '%Y-%m-%dT%H:%M:%S')
                            except Exception:
                                try:
                                    wdate = _dt.datetime.strptime(dtstr, '%Y-%m-%d')
                                except Exception:
                                    wdate = _dt.datetime.utcnow()
                        else:
                            wdate = _dt.datetime.utcnow()
                    except Exception:
                        wdate = _dt.datetime.utcnow()
                    logged = session.get('operator_name') or session.get('operator_id') or None
                    # store only the DATE portion (models.ItemWastage.wastage_date is a DATE)
                    wd = (wdate.date() if hasattr(wdate, 'date') else None)
                    wastage = ItemWastage(
                        stock_id=stock.id,
                        accessory_type=stock.accessory_type,
                        item_name=stock.item_name,
                        wastage_qty=wastage_qty,
                        prev_available=(prev_available or 0),
                        new_available=new_avail,
                        wastage_date=wd,
                        reason=(data.get('reason') or None),
                        logged_user=logged
                    )
                    db.session.add(wastage)
        except Exception as ex:
            # Log the error and continue; don't block the main update
            try:
                from flask import current_app
                current_app.logger.exception('Failed to create ItemWastage audit: %s', ex)
            except Exception:
                pass

        db.session.commit()
        
        # Update daily stock for this item
        try:
            item_name = stock.item_name
            if item_name:
                update_single_item_daily_stock(item_name)
                print(f"[ITEM_STOCK PUT] ✅ Updated daily stock for {item_name}", file=sys.stderr, flush=True)
        except Exception as daily_err:
            print(f"[ITEM_STOCK PUT] ⚠️ Failed to update daily stock: {daily_err}", file=sys.stderr, flush=True)
        
        return jsonify({'success': True, 'id': stock.id})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@item_stocks_bp.route('/api/item_stocks/<int:stock_id>/delete', methods=['POST'])
@item_stocks_bp.route('/api/item_stocks/<stock_id>/delete', methods=['POST'])
def soft_delete_item_stock(stock_id):
    try:
        from models import ItemStock
        stock = ItemStock.query.get(stock_id)
        if not stock:
            return jsonify({'error': 'Not found'}), 404
        stock.operation = 'Delete'
        stock.logged_user = session.get('operator_id') or session.get('user_id') or session.get('user_name') or stock.logged_user
        db.session.commit()
        return jsonify({'message': 'Item stock marked deleted', 'id': stock.id})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@item_stocks_bp.route('/api/item_stocks/<int:stock_id>', methods=['DELETE'])
def delete_item_stock(stock_id):
    """Also accept DELETE on the resource path for clients using DELETE method."""
    try:
        from models import ItemStock
        stock = ItemStock.query.get(stock_id)
        if not stock:
            return jsonify({'error': 'Not found'}), 404
        # Soft-delete for safety (preserve history)
        stock.operation = 'Delete'
        stock.logged_user = session.get('operator_id') or stock.logged_user
        db.session.commit()
        return jsonify({'message': 'Item stock marked deleted', 'id': stock.id})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
@item_stocks_bp.route('/api/accessory_types', methods=['GET'])
def get_accessory_types():
    try:
        from models import AccessoryItem
        types = db.session.query(AccessoryItem.accessory_type).distinct().all()
        return jsonify([t[0] for t in types if t[0]])
    except Exception:
        return jsonify([])

@item_stocks_bp.route('/api/item_names', methods=['GET'])
def get_item_names():
    try:
        from models import AccessoryItem
        accessory_type = request.args.get('accessory_type')
        q = db.session.query(AccessoryItem.item_name).distinct()
        if accessory_type:
            q = q.filter(AccessoryItem.accessory_type == accessory_type)
        names = q.all()
        return jsonify([n[0] for n in names if n[0]])
    except Exception:
        return jsonify([])


@item_stocks_bp.route('/api/item_stocks/export', methods=['GET'])
def export_item_stocks():
    """Export item_stocks as XLSX."""
    try:
        from models import ItemStock
        import io
        import pandas as pd
        rows = ItemStock.query.order_by(ItemStock.id.desc()).all()
        data = []
        for r in rows:
            data.append({
                'id': r.id,
                'receipt_no': r.receipt_no,
                'accessory_type': r.accessory_type,
                'item_name': r.item_name,
                'vendor_id': r.vendor_id,
                'invoice_date': r.invoice_date.strftime('%Y-%m-%d') if getattr(r, 'invoice_date', None) else '',
                'total_qty': r.total_qty,
                'available_qty': r.available_qty,
                'date_time': r.date_time.strftime('%Y-%m-%d %H:%M:%S') if getattr(r, 'date_time', None) else '',
                'logged_user': r.logged_user,
                'operation': r.operation
            })
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='ItemStocks')
        output.seek(0)
        from flask import send_file
        return send_file(output, download_name='item_stocks_export.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        try:
            from flask import current_app
            current_app.logger.exception('Failed to export item_stocks: %s', e)
        except Exception:
            pass
        return jsonify({'error': str(e)}), 500


@item_stocks_bp.route('/api/item_stocks/export_management', methods=['POST'])
def export_item_stocks_management():
    """Accept aggregated management rows (JSON) and return an XLSX file."""
    try:
        import io
        import pandas as pd
        data = request.get_json() or []
        # Expect data to be a list of dicts with management columns
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='ItemStockManagement')
        output.seek(0)
        from flask import send_file
        return send_file(output, download_name='item_stock_management_export.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        try:
            from flask import current_app
            current_app.logger.exception('Failed to export item stock management: %s', e)
        except Exception:
            pass
        return jsonify({'error': str(e)}), 500


@item_stocks_bp.route('/api/item_wastage', methods=['POST'])
def create_item_wastage():
    """
    Create a new item wastage record in the item_wastage table.
    This should be used instead of creating wastage entries in item_stocks.
    """
    try:
        data = request.get_json() or {}
        from models import ItemWastage, ItemStock
        import datetime
        
        # Get logged user from session - try multiple possible session keys
        logged_user_val = (
            session.get('operator_id') or 
            session.get('operator_name') or
            session.get('user_id') or 
            session.get('user_name') or 
            session.get('username') or
            'Unknown'
        )
        
        # Debug: print session contents to see what's available
        print(f"[ITEM_WASTAGE] Session keys: {list(session.keys())}", file=sys.stderr, flush=True)
        print(f"[ITEM_WASTAGE] Logged user resolved to: {logged_user_val}", file=sys.stderr, flush=True)
        
        # Required fields
        item_name = data.get('item_name')
        wastage_qty = data.get('wastage_qty') or data.get('total_qty')
        
        if not item_name:
            return jsonify({'error': 'item_name is required'}), 400
        
        try:
            wastage_qty = float(wastage_qty)
        except (TypeError, ValueError):
            return jsonify({'error': 'Invalid wastage_qty'}), 400
        
        if wastage_qty <= 0:
            return jsonify({'error': 'wastage_qty must be greater than 0'}), 400
        
        # Get current available qty from daily stock snapshot (closing stock)
        # This is more accurate than individual stock records
        from models import ItemDailyStock
        
        today = datetime.date.today()
        daily_stock = ItemDailyStock.query.filter_by(
            item_name=item_name,
            date=today
        ).first()
        
        prev_available = 0.0
        stock_id = None
        accessory_type = data.get('accessory_type') or ''
        
        if daily_stock:
            # Use closing stock from daily snapshot
            prev_available = float(daily_stock.closing_stock or 0)
            accessory_type = daily_stock.accessory_type or data.get('accessory_type') or ''
            print(f"[ITEM_WASTAGE] Using daily closing stock: {prev_available} for {item_name}", file=sys.stderr, flush=True)
        else:
            # No daily snapshot yet - create one first
            print(f"[ITEM_WASTAGE] No daily snapshot found for {item_name}, creating one...", file=sys.stderr, flush=True)
            try:
                update_single_item_daily_stock(item_name, today)
                # Retry fetching after creation
                daily_stock = ItemDailyStock.query.filter_by(item_name=item_name, date=today).first()
                if daily_stock:
                    prev_available = float(daily_stock.closing_stock or 0)
                    accessory_type = daily_stock.accessory_type or data.get('accessory_type') or ''
                    print(f"[ITEM_WASTAGE] Created daily snapshot, closing stock: {prev_available}", file=sys.stderr, flush=True)
            except Exception as snap_err:
                print(f"[ITEM_WASTAGE] Failed to create daily snapshot: {snap_err}", file=sys.stderr, flush=True)
        
        # Get a stock_id for reference (latest stock record for this item)
        stock_record = ItemStock.query.filter_by(item_name=item_name).filter(
            ItemStock.operation != 'Delete'
        ).order_by(ItemStock.date_time.desc()).first()
        
        if stock_record:
            stock_id = stock_record.id
            if not accessory_type:
                accessory_type = stock_record.accessory_type or ''
        
        # Validate: wastage cannot exceed available
        if wastage_qty > prev_available:
            return jsonify({'error': f'Wastage qty ({wastage_qty}) exceeds available stock ({prev_available})'}), 400
        
        new_available = max(0.0, prev_available - wastage_qty)
        
        # Parse wastage date
        wastage_date_str = data.get('wastage_date') or data.get('date_time')
        wastage_date = None
        if wastage_date_str:
            try:
                wastage_date = datetime.datetime.strptime(wastage_date_str, '%Y-%m-%d').date()
            except Exception:
                try:
                    wastage_date = datetime.datetime.strptime(wastage_date_str, '%Y-%m-%dT%H:%M:%S').date()
                except Exception:
                    wastage_date = datetime.date.today()
        else:
            wastage_date = datetime.date.today()
        
        # Create wastage record
        wastage = ItemWastage(
            stock_id=stock_id,
            accessory_type=accessory_type,
            item_name=item_name,
            wastage_qty=wastage_qty,
            prev_available=prev_available,
            new_available=new_available,
            wastage_date=wastage_date,
            reason=data.get('reason') or '',
            logged_user=logged_user_val
        )
        
        # Debug: Confirm logged_user value before saving
        print(f"[ITEM_WASTAGE] Creating wastage record with logged_user='{logged_user_val}'", file=sys.stderr, flush=True)
        print(f"[ITEM_WASTAGE] Wastage object logged_user='{wastage.logged_user}'", file=sys.stderr, flush=True)
        
        db.session.add(wastage)
        db.session.commit()
        
        # Debug: Confirm after commit
        print(f"[ITEM_WASTAGE] ✅ Committed wastage record ID={wastage.id}, logged_user='{wastage.logged_user}'", file=sys.stderr, flush=True)
        
        print(f"[ITEM_WASTAGE] ✅ Wastage recorded in item_wastage table: {wastage_qty} units of {item_name}, logged_user={logged_user_val}", file=sys.stderr, flush=True)
        print(f"[ITEM_WASTAGE] Stock before: {prev_available}, Stock after: {new_available}", file=sys.stderr, flush=True)
        
        # Update daily stock for this item (will recalculate closing stock including this wastage)
        try:
            update_single_item_daily_stock(item_name, wastage_date)
            print(f"[ITEM_WASTAGE] ✅ Updated daily stock snapshot for {item_name} on {wastage_date}", file=sys.stderr, flush=True)
        except Exception as daily_err:
            print(f"[ITEM_WASTAGE] ⚠️ Failed to update daily stock: {daily_err}", file=sys.stderr, flush=True)
        
        return jsonify({
            'success': True, 
            'message': 'Wastage recorded successfully',
            'wastage_id': wastage.id,
            'prev_available': prev_available,
            'new_available': new_available
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"[ITEM_WASTAGE] ❌ Error: {e}", file=sys.stderr, flush=True)
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@item_stocks_bp.route('/api/item_wastage', methods=['GET'])
def get_item_wastage():
    """
    Get item wastage records from item_wastage table.
    Query params:
    - item_name: filter by item name
    - start_date: filter by start date (YYYY-MM-DD)
    - end_date: filter by end date (YYYY-MM-DD)
    """
    try:
        from models import ItemWastage
        
        query = ItemWastage.query
        
        # Filter by item_name if provided
        item_name = request.args.get('item_name')
        if item_name:
            query = query.filter_by(item_name=item_name)
        
        # Filter by date range if provided
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        
        if start_date:
            try:
                start_dt = datetime.datetime.strptime(start_date, '%Y-%m-%d').date()
                query = query.filter(ItemWastage.wastage_date >= start_dt)
            except Exception:
                pass
        
        if end_date:
            try:
                end_dt = datetime.datetime.strptime(end_date, '%Y-%m-%d').date()
                query = query.filter(ItemWastage.wastage_date <= end_dt)
            except Exception:
                pass
        
        # Order by wastage_date desc, then created_at desc
        records = query.order_by(ItemWastage.wastage_date.desc(), ItemWastage.created_at.desc()).all()
        
        return jsonify([r.to_dict() for r in records])
        
    except Exception as e:
        print(f"[ITEM_WASTAGE GET] Error: {e}", file=sys.stderr, flush=True)
        import traceback
        traceback.print_exc()
        return jsonify([])


@item_stocks_bp.route('/api/item_wastage/export', methods=['GET'])
def export_item_wastage():
    """Export item_wastage as CSV (Excel-friendly)."""
    try:
        # Export as .xlsx using pandas
        from models import ItemWastage
        import io
        import pandas as pd
        # Query all wastage rows ordered by created_at desc
        rows = ItemWastage.query.order_by(ItemWastage.created_at.desc()).all()
        data = []
        for r in rows:
            data.append({
                'id': r.id,
                'stock_id': r.stock_id,
                'accessory_type': r.accessory_type,
                'item_name': r.item_name,
                'wastage_qty': r.wastage_qty,
                'prev_available': r.prev_available,
                'new_available': r.new_available,
                'wastage_date': r.wastage_date.strftime('%Y-%m-%d') if getattr(r, 'wastage_date', None) else '',
                'reason': r.reason,
                'logged_user': r.logged_user,
                'created_at': r.created_at.strftime('%Y-%m-%d %H:%M:%S') if getattr(r, 'created_at', None) else ''
            })
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Wastage')
        output.seek(0)
        from flask import send_file
        return send_file(output, download_name='item_wastage_export.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        try:
            from flask import current_app
            current_app.logger.exception('Failed to export item_wastage: %s', e)
        except Exception:
            pass
        return jsonify({'error': str(e)}), 500


@item_stocks_bp.route('/api/item_returns/export', methods=['GET'])
def export_item_returns():
    """Export item_returns as XLSX."""
    try:
        from models import ItemReturn
        import io
        import pandas as pd
        rows = ItemReturn.query.order_by(ItemReturn.created_at.desc()).all()
        data = []
        for r in rows:
                data.append({
                'id': r.id,
                'invoice_no': r.invoice_no,
                'stock_id': r.stock_id,
                'accessory_type': r.accessory_type,
                'item_name': r.item_name,
                'returned_qty': r.returned_qty,
                'vendor_id': r.vendor_id,
                'invoice_date': r.invoice_date.strftime('%Y-%m-%d') if getattr(r, 'invoice_date', None) else '',
                'region': r.region,
                'logged_user': r.logged_user,
                'operation': r.operation,
                'created_at': r.created_at.strftime('%Y-%m-%d %H:%M:%S') if getattr(r, 'created_at', None) else ''
            })
        df = pd.DataFrame(data)
        # Add S.No column
        try:
            df.insert(0, 'S.No', range(1, len(df) + 1))
        except Exception:
            pass
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='ItemReturns')
        output.seek(0)
        from flask import send_file
        return send_file(output, download_name='item_returns_export.xlsx', as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        try:
            from flask import current_app
            current_app.logger.exception('Failed to export item_returns: %s', e)
        except Exception:
            pass
        return jsonify({'error': str(e)}), 500
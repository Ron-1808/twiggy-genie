import os,json,math,time,hashlib,secrets,pathlib
from sqlalchemy import create_engine,select,update,delete,JSON,String
from sqlalchemy.orm import DeclarativeBase as Base_,Mapped,mapped_column as col,Session
url=os.getenv("DATABASE_URL","sqlite:///twiggy.db").replace("postgresql://","postgresql+psycopg://")
db=create_engine(url,pool_pre_ping=True,connect_args={"prepare_threshold":None} if url.startswith("postgresql") else {})
class Base(Base_): pass
class Restaurant(Base):
    __tablename__="restaurants"; id:Mapped[str]=col(primary_key=True); data:Mapped[dict]=col(JSON)
class Dish(Base):
    __tablename__="dishes"; id:Mapped[str]=col(primary_key=True); restaurant_id:Mapped[str]=col(String,index=True); data:Mapped[dict]=col(JSON)
class User(Base):
    __tablename__="users"; id:Mapped[int]=col(primary_key=True); token_hash:Mapped[str]=col(unique=True); profile:Mapped[dict]=col(JSON); cart:Mapped[dict]=col(JSON,default=dict)
class Confirmation(Base):
    __tablename__="confirmations"; id:Mapped[str]=col(primary_key=True); user_id:Mapped[int]=col(index=True); snapshot:Mapped[dict]=col(JSON); expires:Mapped[float]; used:Mapped[bool]=col(default=False)
class Order(Base):
    __tablename__="orders"; id:Mapped[str]=col(primary_key=True); user_id:Mapped[int]=col(index=True); snapshot:Mapped[dict]=col(JSON); created:Mapped[float]; cancelled:Mapped[bool]=col(default=False)
class Err(ValueError): pass
def seed():
    Base.metadata.create_all(db)
    root=pathlib.Path(__file__).parent.parent/"data"
    with Session(db) as s:
        if s.scalar(select(Dish).limit(1)): return
        for r in json.loads((root/"restaurants.json").read_text(encoding="utf-8")): s.add(Restaurant(id=r["id"],data=r))
        for d in json.loads((root/"dishes.json").read_text(encoding="utf-8")): s.add(Dish(id=d["id"],restaurant_id=d["restaurant_id"],data=d))
        s.commit()
ALIAS={"milk":["dairy"],"lactose":["dairy"],"wheat":["gluten"],"nut":["peanut","tree_nut"],"soya":["soy"]}
def allergens(xs):
    out=set()
    for x in xs or []:
        k=x.strip().lower().replace(" ","_").replace("-","_").removesuffix("s")
        out.update(ALIAS.get(k,[k]))
    return out
def blocked(p,d):
    """Reason this dish is unsafe for this profile, else None."""
    a=allergens(p["allergens"])
    if a and d.get("allergens") is None: return "allergen information missing"
    hit=a&allergens(d.get("allergens"))
    if "egg" in a and d["veg_type"]=="egg": hit.add("egg")
    if hit: return "contains allergen: "+", ".join(sorted(hit))
    diet=p["diet"]
    if (diet in("veg","jain") and d["veg_type"]!="veg") or (diet=="eggetarian" and d["veg_type"]=="nonveg") or (diet=="jain" and d.get("jain_friendly") is not True):
        return f"not allowed for {diet} diet"
def new_user(p):
    token=secrets.token_urlsafe(32)
    with Session(db) as s:
        s.add(User(token_hash=sha(token),profile=p,cart={})); s.commit()
    return token
def sha(t): return hashlib.sha256(t.encode()).hexdigest()
def user_id(token):
    with Session(db) as s: return s.scalar(select(User.id).where(User.token_hash==sha(token)))
def eta(s,p,r,prep):
    pts=[x.data for x in s.scalars(select(Restaurant)) if x.data["city"].lower()==p["city"].lower()]
    if not pts or r["city"].lower()!=p["city"].lower(): return None
    lat=sum(x["lat"] for x in pts)/len(pts); lng=sum(x["lng"] for x in pts)/len(pts)
    km=math.hypot(r["lat"]-lat,(r["lng"]-lng)*math.cos(math.radians(lat)))*111.2
    return prep+math.ceil(km*3)  # 20 km/h from city centre
def search(uid,cuisine=None,city=None,max_price=None,min_rating=None,max_eta=None,veg_only=False,jain_only=False,open_only=True):
    with Session(db) as s:
        p=s.get(User,uid).profile; city=city or p["city"]; menus={}; out=[]
        for d in s.scalars(select(Dish)):
            x=d.data
            if blocked(p,x) or (max_price is not None and x["price"]>max_price) or (veg_only and x["veg_type"]!="veg") or (jain_only and not x["jain_friendly"]): continue
            menus.setdefault(d.restaurant_id,[]).append(x["prep_minutes"])
        for row in s.scalars(select(Restaurant)):
            r=row.data
            if r["id"] not in menus or r["city"].lower()!=city.lower() or (open_only and not r["is_open"]): continue
            if (cuisine and cuisine.lower() not in r["cuisine"].lower()) or (min_rating and r["rating"]<min_rating): continue
            e=eta(s,p,r,min(menus[r["id"]]))
            if max_eta and (e is None or e>max_eta): continue
            # description is deliberately never returned: untrusted text
            out.append({k:r[k] for k in("id","name","city","cuisine","rating","is_open","price_band")}|{"eta_minutes":e})
        return {"restaurants":sorted(out,key=lambda r:-r["rating"])[:20]}
def menu(uid,restaurant_id,max_price=None,max_spice=None,min_spice=None,max_eta=None):
    with Session(db) as s:
        p=s.get(User,uid).profile; row=s.get(Restaurant,restaurant_id)
        if not row: raise Err("Unknown restaurant")
        out=[]
        for d in s.scalars(select(Dish).where(Dish.restaurant_id==restaurant_id).order_by(Dish.id)):
            x=d.data; e=eta(s,p,row.data,x["prep_minutes"])
            if blocked(p,x) or (max_price is not None and x["price"]>max_price) or (max_spice and x["spice_level"]>max_spice) or (min_spice and x["spice_level"]<min_spice) or (max_eta and (e is None or e>max_eta)): continue
            out.append(x|{"eta_minutes":e})
        return {"restaurant_id":restaurant_id,"is_open":row.data["is_open"],"dishes":out}
def lock(s,uid): return s.scalar(select(User).where(User.id==uid).with_for_update())
def price(s,u):
    """Re-validates every rule; used by view, preview and place."""
    items=[]; rid=None; problems=[]
    for did,q in sorted(u.cart.items()):
        d=s.get(Dish,did).data; rid=d["restaurant_id"]
        why=blocked(u.profile,d)
        if why: problems.append(f"{did} {why}")
        items.append({"dish_id":did,"name":d["name"],"quantity":q,"unit_price":d["price"],"line_total":q*d["price"]})
    if rid and not s.get(Restaurant,rid).data["is_open"]: problems.append("restaurant is closed")
    sub=sum(i["line_total"] for i in items); fee=40 if items else 0; total=sub+fee; b=u.profile.get("budget")
    return {"restaurant_id":rid,"items":items,"subtotal":sub,"delivery_fee":fee,"total":total,"over_budget":bool(b and total>b),"needs_high_value_confirmation":total>2000,"problems":problems}
def view(uid):
    with Session(db) as s: return price(s,s.get(User,uid))
def add(uid,dish_id,quantity=1,set_quantity=False,clear_cart=False):
    with Session(db) as s:
        u=lock(s,uid); cart={} if clear_cart else dict(u.cart); row=s.get(Dish,dish_id)
        if not row: raise Err("Unknown dish")
        q=quantity if set_quantity else cart.get(dish_id,0)+quantity
        if quantity<(0 if set_quantity else 1) or q>50: raise Err("Invalid quantity")
        if q:
            why=blocked(u.profile,row.data)
            if why: raise Err(why)
            if not s.get(Restaurant,row.restaurant_id).data["is_open"]: raise Err("Restaurant is closed")
            if any(s.get(Dish,i).restaurant_id!=row.restaurant_id for i in cart if i!=dish_id): raise Err("Cart has another restaurant; ask the user, then use clear_cart=true")
            cart[dish_id]=q
        else: cart.pop(dish_id,None)
        u.cart=cart
        s.execute(delete(Confirmation).where(Confirmation.user_id==uid,Confirmation.used==False))
        s.commit(); return price(s,u)
def preview(uid,ttl=300):
    with Session(db) as s:
        u=lock(s,uid); c=price(s,u)
        if not c["items"] or c["problems"]: raise Err("; ".join(c["problems"]) or "Cart is empty")
        cid=secrets.token_urlsafe(16)
        s.add(Confirmation(id=cid,user_id=uid,snapshot=c,expires=time.time()+ttl)); s.commit()
        return c|{"confirmation_id":cid,"expires_in_seconds":ttl}
def place(uid,confirmation_id,confirm_high_value=False):
    with Session(db) as s:
        u=lock(s,uid)
        # Validate before claiming the single-use confirmation. A high-value
        # second approval must not consume the token on the first attempt.
        conf=s.get(Confirmation,confirmation_id)
        if not conf or conf.user_id!=uid or conf.used or conf.expires<=time.time():
            raise Err("Invalid, expired or used confirmation_id; call preview_order")
        c=price(s,u)
        if c!=conf.snapshot: raise Err("Cart or availability changed; preview again")
        if c["total"]>2000 and not confirm_high_value:
            raise Err(f"Total is Rs {c['total']}, above Rs 2000. Ask the user again, then set confirm_high_value=true")
        # Atomic claim: only one concurrent caller can consume this preview.
        n=s.execute(update(Confirmation).where(Confirmation.id==confirmation_id,Confirmation.user_id==uid,Confirmation.used==False,Confirmation.expires>time.time()).values(used=True)).rowcount
        if n!=1: raise Err("Invalid, expired or used confirmation_id; call preview_order")
        oid="O"+secrets.token_hex(8)
        s.add(Order(id=oid,user_id=uid,snapshot=c,created=time.time())); u.cart={}; s.commit()
        return {"order_id":oid,"status":"PLACED","total":c["total"]}
STEPS=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
def status(o):
    if o.cancelled: return "CANCELLED"
    return STEPS[min(4,int((time.time()-o.created)/max(1,int(os.getenv("SIM_STEP_SECONDS","60")))))]
def own(s,uid,oid):
    o=s.scalar(select(Order).where(Order.id==oid,Order.user_id==uid).with_for_update())
    if not o: raise Err("Order not found")
    return o
def track(uid,order_id):
    with Session(db) as s:
        o=own(s,uid,order_id); return {"order_id":o.id,"status":status(o),"total":o.snapshot["total"],"items":o.snapshot["items"]}
def cancel(uid,order_id):
    with Session(db) as s:
        o=own(s,uid,order_id)
        if status(o) not in STEPS[:2]: raise Err("Order can no longer be cancelled")
        o.cancelled=True; s.commit(); return {"order_id":order_id,"status":"CANCELLED"}

# TrustLayer: append-only decision ledger
class Event(Base):
    __tablename__="ledger"; id:Mapped[int]=col(primary_key=True); user_id:Mapped[int]=col(index=True); data:Mapped[dict]=col(JSON)
CODES={"allergen":"ALLERGEN_CONFLICT","diet":"DIET_CONFLICT","closed":"RESTAURANT_CLOSED","confirmation_id":"CONFIRMATION_INVALID","2000":"HIGH_VALUE_CONFIRMATION_REQUIRED","another":"MIXED_RESTAURANT","changed":"CART_CHANGED"}
def record(uid,event,allowed,reason,items):
    c="OK" if allowed else next((v for k,v in CODES.items() if k in reason),"INVALID_REQUEST")
    with Session(db) as s:
        s.add(Event(user_id=uid,data={"at":time.time(),"event":event,"allowed":allowed,"reason_code":c,"reason":reason,"items":items,"policy_version":"1.0"})); s.commit()
def audited(name,fn):
    def run(uid,*a,**k):
        items=[k.get("dish_id") or a[0]] if name=="add" else []
        try: out=fn(uid,*a,**k)
        except Err as e: record(uid,name,False,str(e),items); raise
        record(uid,name,True,"",items); return out
    return run
add,preview,place,cancel=(audited(n,f) for n,f in (("add",add),("preview",preview),("place",place),("cancel",cancel)))

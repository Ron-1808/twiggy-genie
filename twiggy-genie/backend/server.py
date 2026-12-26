import contextlib
from typing import Any,Literal
from pydantic import BaseModel,Field
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from starlette.responses import JSONResponse
from mcp.server.fastmcp import FastMCP,Context
from mcp.server.transport_security import TransportSecuritySettings
from . import core,web
mcp=FastMCP("twiggy-genie",stateless_http=True,json_response=True,transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
class Item(BaseModel): dish_id:str; name:str; quantity:int; unit_price:int; line_total:int
class Cart(BaseModel): restaurant_id:str|None; items:list[Item]; subtotal:int; delivery_fee:int; total:int; over_budget:bool; needs_high_value_confirmation:bool; problems:list[str]
class Preview(Cart): confirmation_id:str; expires_in_seconds:int
class Search(BaseModel): restaurants:list[dict[str,Any]]
class Menu(BaseModel): restaurant_id:str; is_open:bool; dishes:list[dict[str,Any]]
class Placed(BaseModel): order_id:str; status:str; total:int
class Tracked(Placed): items:list[Item]
class Cancelled(BaseModel): order_id:str; status:str
def uid(ctx): return core.user_id(ctx.request_context.request.headers["authorization"][7:])
@mcp.tool()
def search_restaurants(ctx:Context,cuisine:str|None=None,city:str|None=None,max_price:int|None=None,min_rating:float|None=None,max_eta:int|None=None,veg_only:bool=False,jain_only:bool=False,open_only:bool=True)->Search:
    """Find restaurants with dishes safe for this user's diet and allergies."""
    return core.search(uid(ctx),cuisine,city,max_price,min_rating,max_eta,veg_only,jain_only,open_only)
@mcp.tool()
def get_menu(ctx:Context,restaurant_id:str,max_price:int|None=None,max_spice:int|None=None,min_spice:int|None=None,max_eta:int|None=None)->Menu:
    """Dishes safe for this user, with price, spice (1-5), allergens and ETA."""
    return core.menu(uid(ctx),restaurant_id,max_price,max_spice,min_spice,max_eta)
@mcp.tool()
def add_to_cart(ctx:Context,dish_id:str,quantity:int=1,set_quantity:bool=False,clear_cart:bool=False)->Cart:
    """Add a dish. set_quantity=true replaces the quantity (0 removes). clear_cart empties the cart first."""
    return core.add(uid(ctx),dish_id,quantity,set_quantity,clear_cart)
@mcp.tool()
def view_cart(ctx:Context)->Cart:
    """Show the user's cart and totals."""
    return core.view(uid(ctx))
@mcp.tool()
def preview_order(ctx:Context)->Preview:
    """Validate the cart and issue a 5-minute single-use confirmation_id. Show it to the user and wait for a yes."""
    return core.preview(uid(ctx))
@mcp.tool()
def place_order(ctx:Context,confirmation_id:str,confirm_high_value:bool=False)->Placed:
    """Place the order ONLY after the user explicitly approves the preview. Above Rs 2000, ask a second time."""
    return core.place(uid(ctx),confirmation_id,confirm_high_value)
@mcp.tool()
def track_order(ctx:Context,order_id:str)->Tracked:
    """Status of the user's own order."""
    return core.track(uid(ctx),order_id)
@mcp.tool()
def cancel_order(ctx:Context,order_id:str)->Cancelled:
    """Cancel the user's own order while PLACED or ACCEPTED."""
    return core.cancel(uid(ctx),order_id)
class Profile(BaseModel):
    diet:Literal["veg","jain","eggetarian","nonveg"]; allergens:list[str]=[]; city:str=Field(min_length=1); budget:int|None=Field(None,gt=0)
inner=mcp.streamable_http_app()
@contextlib.asynccontextmanager
async def life(app):
    core.seed()
    async with mcp.session_manager.run(): yield
api=FastAPI(lifespan=life)
@api.post("/api/eval/token")
def token(p:Profile): return {"token":core.new_user(p.model_dump())}
web.mcp=mcp
api.include_router(web.r)
api.mount("/static",StaticFiles(directory=str(Path(__file__).parent/"static")),name="static")
api.mount("/",inner)
class Auth:
    def __init__(self,app): self.app=app
    async def __call__(self,scope,receive,send):
        if scope["type"]=="http" and scope["path"].rstrip("/")=="/mcp":
            h=dict(scope["headers"]).get(b"authorization",b"").decode()
            if not (h.startswith("Bearer ") and core.user_id(h[7:])):
                return await JSONResponse({"error":"invalid bearer token"},401)(scope,receive,send)
        await self.app(scope,receive,send)
api.add_middleware(Auth)
app=api

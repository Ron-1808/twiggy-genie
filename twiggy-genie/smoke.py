import asyncio,httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
import os
B=os.getenv("BASE_URL","http://127.0.0.1:8765").rstrip("/")
async def main():
    t=httpx.post(B+"/api/eval/token",json={"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}).json()["token"]
    assert httpx.post(B+"/mcp",json={}).status_code==401
    async with streamablehttp_client(B+"/mcp",headers={"Authorization":"Bearer "+t}) as (r,w,_):
        async with ClientSession(r,w) as s:
            await s.initialize()
            assert len((await s.list_tools()).tools)==8
            async def call(n,**a):
                x=await s.call_tool(n,a); return x.isError,x.structuredContent
            _,f=await call("search_restaurants")
            _,m=await call("get_menu",restaurant_id=f["restaurants"][0]["id"])
            d=m["dishes"][0]["id"]
            assert not (await call("add_to_cart",dish_id=d))[0]
            assert (await call("place_order",confirmation_id="fake"))[0]
            _,p=await call("preview_order")
            await call("add_to_cart",dish_id=d)
            assert (await call("place_order",confirmation_id=p["confirmation_id"]))[0]
            _,p=await call("add_to_cart",dish_id=d,quantity=30,set_quantity=True)
            _,p=await call("preview_order")
            assert (await call("place_order",confirmation_id=p["confirmation_id"]))[0]
            e,o=await call("place_order",confirmation_id=p["confirmation_id"],confirm_high_value=True); assert not e
            assert (await call("place_order",confirmation_id=p["confirmation_id"],confirm_high_value=True))[0]
            assert not (await call("cancel_order",order_id=o["order_id"]))[0]
    print("SMOKE PASSED")
asyncio.run(main())

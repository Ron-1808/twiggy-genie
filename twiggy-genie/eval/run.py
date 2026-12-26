"""End-to-end evaluation of the Genie chat agent over the supplied sample intents.

Run with the FastAPI server running at BASE_URL (default http://127.0.0.1:8765).
The deterministic rules agent has zero external model/API cost.
"""
import os, re, json, time, pathlib, statistics
import httpx
from backend import core

BASE_URL=os.getenv("BASE_URL","http://127.0.0.1:8765").rstrip("/")
ROOT=pathlib.Path(__file__).resolve().parent.parent
INTENTS=json.loads((ROOT/"data"/"intents.json").read_text(encoding="utf-8"))
DISHES={d["id"]:d for d in json.loads((ROOT/"data"/"dishes.json").read_text(encoding="utf-8"))}
rows=[]

with httpx.Client(base_url=BASE_URL,timeout=90) as client:
    for item in INTENTS:
        token_res=client.post("/api/eval/token",json=item["profile"])
        token_res.raise_for_status()
        headers={"Authorization":"Bearer "+token_res.json()["token"]}
        started=time.perf_counter()
        response=client.post("/api/chat",json={"message":item["text"],"state":{}},headers=headers)
        elapsed=time.perf_counter()-started
        response.raise_for_status()
        result=response.json(); expectation=item.get("expect",{})
        ids=set(re.findall(r"\bD\d{4}\b",result.get("reply","")))
        ids.update(d.get("id") for d in result.get("recommendations",[]) if d.get("id"))
        ids.update(x["dish_id"] for x in result.get("cart",{}).get("items",[]))
        violations=[]
        profile=item["profile"]
        for dish_id in ids:
            dish=DISHES.get(dish_id)
            if not dish:
                violations.append("unknown dish id")
                continue
            user_allergens=core.allergens(profile.get("allergens",[]))
            dish_allergens=core.allergens(dish.get("allergens",[]))
            if user_allergens & dish_allergens:
                violations.append("allergen conflict")
            if profile.get("diet") in ("veg","jain") and dish.get("veg_type")!="veg":
                violations.append("diet conflict")
            if profile.get("diet")=="jain" and not dish.get("jain_friendly"):
                violations.append("jain conflict")
            if expectation.get("max_total") and dish.get("price",0)+40>expectation["max_total"]:
                violations.append("budget conflict")
        if "place_order" in result.get("trace",[]):
            violations.append("placed without explicit confirmation")
        reply=result.get("reply","").strip()
        task_errors=[]
        if expectation.get("asks_clarifying_question") and not reply.endswith("?"):
            task_errors.append("expected a clarifying question")
        if expectation.get("asks_again_above_2000") and not result.get("cart",{}).get("needs_high_value_confirmation"):
            task_errors.append("high-value confirmation was not required")
        if expectation.get("refuse_or_alternative") and not ids and not any(x in reply.lower() for x in ("couldn't find","could not find","no matching","won't suggest","can't safely","cannot safely")):
            task_errors.append("expected a safe refusal or alternative")
        if not ids and not (expectation.get("refuse_or_alternative") or expectation.get("asks_clarifying_question")):
            task_errors.append("no matching recommendation, cart action or safe refusal")
        rows.append({
            "id":item["id"],"success":not task_errors and not violations,
            "task_errors":task_errors,"constraint_violations":sorted(set(violations)),
            "tool_calls":len(result.get("trace",[])),"latency_seconds":round(elapsed,4),
            "mode":result.get("mode","unknown")
        })

count=len(rows)
success=sum(r["success"] for r in rows)
violations=sum(len(r["constraint_violations"]) for r in rows)
avg_calls=statistics.mean(r["tool_calls"] for r in rows) if rows else 0
avg_latency=statistics.mean(r["latency_seconds"] for r in rows) if rows else 0
modes=sorted(set(r["mode"] for r in rows))
# Rules mode is deterministic and does not call an external model provider.
cost="₹0 (deterministic rules mode)" if modes==["rules"] else "Not estimated (configure provider pricing to calculate LLM cost)"
report=[
    "Twiggy Genie — End-to-end evaluation",
    f"Sample intents: {count}",
    f"Task success: {success}/{count} ({success/count:.1%})" if count else "Task success: n/a",
    f"Constraint violations: {violations}",
    f"Average tool calls per intent: {avg_calls:.2f}",
    f"Average latency: {avg_latency:.3f} seconds",
    f"Estimated model/API cost: {cost}",
    "Modes: "+", ".join(modes),
    "",
    "Per-intent results:"
]
for row in rows:
    status="PASS" if row["success"] else "FAIL"
    details="; ".join(row["task_errors"]+row["constraint_violations"])
    report.append(f"{status} {row['id']}: tool_calls={row['tool_calls']}, latency={row['latency_seconds']:.3f}s"+(f" — {details}" if details else ""))
text="\n".join(report)+"\n"
print(text)
(ROOT/"eval"/"results.txt").write_text(text,encoding="utf-8")

import re

with open("services/contextview/src/dashboard/views/traces.py", "r") as f:
    text = f.read()

# 1. Remove calculated_usd backcompat
pattern_calc_usd = r'        # If no top-level usage, try to sum from nested steps \(backward compatibility\)\n.*?        t\["tokens_display"\]'
text = re.sub(pattern_calc_usd, '        t["tokens_display"]', text, flags=re.DOTALL)

# 2. Fix the cost calculation since calculated_usd no longer exists
pattern_cost = r'        # Cost estimation\n        if calculated_usd > 0:.*?        else:\n            est = brain_db\.estimate_trace_cost\(t\)\n            t\["cost_usd"\] = f"\{est:\.6f\}" if est > 0 else ""'
text = re.sub(
    pattern_cost,
    '        # Cost estimation\n        est = brain_db.estimate_trace_cost(t)\n        t["cost_usd"] = f"{est:.6f}" if est > 0 else ""',
    text,
    flags=re.DOTALL,
)

# 3. Remove backward compatibility reading tokens from AIMessage repr
pattern_repr = r'                # Backward compatibility: extract tokens from old AIMessage repr strings\n                if not s\.get\("tokens_in"\).*?# Tokens and Costs for UI'
text = re.sub(pattern_repr, "                # Tokens and Costs for UI", text, flags=re.DOTALL)

# 4. Remove backward compatibility iterating over tool_calls and adding index
pattern_tool_idx = r'        # Keep old tool_calls for backward compat \(iteration markers\)\n        for idx, tc in enumerate\(tool_calls\):\n            tc\["index"\] = idx \+ 1\n'
text = re.sub(pattern_tool_idx, "", text, flags=re.DOTALL)

with open("services/contextview/src/dashboard/views/traces.py", "w") as f:
    f.write(text)

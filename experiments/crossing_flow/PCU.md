# Allenganj passenger car unit experiment

Use the [refined P1 calendar](ALLENGANJ-P1.md#conservative-replay-experiment) from December 9, 13:00–13:30 IST. The source is a set of model proposals. All outputs remain provisional even when a reviewed factor set is supplied.

## Reproduce

```powershell
python -m experiments.crossing_flow.pcu --calendar local-captures/allenganj-refined-v1/calendar.csv --policy experiments/crossing_flow/pcu.demo.json --mapping experiments/crossing_flow/pcu.uvh26.json --output local-captures/allenganj-pcu-demo-v1.json
python -m unittest discover -s experiments/crossing_flow -p "test_*.py"
```

Choose a new output filename for each scenario. The report embeds both configurations and their hashes, the source calendar hash, gate versions, coverage, original class counts, class contributions and exclusion reasons. Decimal amounts are serialized as strings. Follow the calendar back to the kept P1 event logs by camera, gate, movement and half-open time interval.

## Demonstration result

| Direction | Proposals | Converted | Excluded | Observed subtotal in PCU |
| --- | ---: | ---: | ---: | ---: |
| Entry | 1,471 | 1,404 | 67 | 1,078.3 |
| Exit | 1,778 | 1,751 | 27 | 1,341.3 |

Five-minute and fifteen-minute rows independently reproduce these subtotals. Use one resolution at a time. Count entries alone for proposed arrivals. The same trip can contribute to both directions. All 48 rows have partial coverage and 94 crossings have unknown classes. No scaling for missing time, substitutions for unknowns or hourly estimates were applied.

## Interpretation

The [factor set](pcu.demo.json) uses invented demonstration weights. The [mapping](pcu.uvh26.json) assigns raw detector labels separately. In particular, three-wheelers are pooled, vans have a separate weight and tempo travellers are grouped with mini-buses. These assumptions need traffic engineer review. Supply a separate versioned policy for each facility and control context. The operator must check that the source matches that context because the calendar has no control-type field. The program checks movement applicability and effective dates, with an exclusive end date.

For each raw class, multiply its count by its factor. Sum known contributions into subtotal. Missing factors and unmapped labels contribute to excluded counts. An unavailable observation has a null subtotal. A fully observed empty bin has zero. Only a complete interval without exclusions receives interval_pcu. A complete quarter can yield an equivalent hourly rate by multiplication by four. Rolling hours require four contiguous complete quarters for the same camera, arm, movement, gate and configuration. The earliest maximum wins ties.

Before municipal use, approve a sourced factor set and mapping, verify camera geometry, collect independent class counts and compare reference PCU to the estimates. Report absolute errors for zero reference values. The current run cannot establish accuracy or junction capacity.

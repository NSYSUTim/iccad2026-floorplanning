# Not a controlled initializer comparison

This preliminary port rebuilt allowed inputs from FloorplanInstance and cast them
to float32. Only 3/100 resulting Astra layouts exactly match the original Astra
baseline. Its score is a valid measurement of that port, but must not establish
the value of replacing only the initializer. The corrected port preserves the
exact seven official arguments and additionally retains the feasible incumbent
unless the repaired result has an input-checkable quality-improvement certificate.
Replacement study: related_astra_guarded_common_val100.

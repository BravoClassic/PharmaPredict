# EXPLAIN ANALYZE of the benchmark queries

## reference clock

```sql
SELECT * FROM vw_reference_clock
```

```
-> Rows fetched before execution  (cost=0..0 rows=1) (actual time=84e-6..126e-6 rows=1 loops=1)

```

## lot balance (one lot)

```sql
SELECT * FROM vw_batch_balance WHERE BatchID = :batch
```

```
-> Rows fetched before execution  (cost=0..0 rows=1) (actual time=0..42e-6 rows=1 loops=1)

```

## lot balance (all lots)

```sql
SELECT * FROM vw_batch_balance
```

```
-> Table scan on vw_batch_balance  (cost=2.5..2.5 rows=0) (actual time=59.6..59.7 rows=504 loops=1)
    -> Materialize  (cost=0..0 rows=0) (actual time=59.6..59.6 rows=504 loops=1)
        -> Table scan on <temporary>  (actual time=59.4..59.5 rows=504 loops=1)
            -> Aggregate using temporary table  (actual time=59.4..59.4 rows=504 loops=1)
                -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.012..14.3 rows=93197 loops=1)
                    -> Table scan on b  (cost=51.7 rows=504) (actual time=0.0065..0.107 rows=504 loops=1)
                    -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.0023..0.022 rows=185 loops=504)

```

## inventory summary (all)

```sql
SELECT * FROM vw_inventory_summary
```

```
-> Table scan on vw_inventory_summary  (cost=2.5..2.5 rows=0) (actual time=60.6..60.6 rows=60 loops=1)
    -> Materialize  (cost=0..0 rows=0) (actual time=60.6..60.6 rows=60 loops=1)
        -> Table scan on <temporary>  (actual time=60.6..60.6 rows=60 loops=1)
            -> Aggregate using temporary table  (actual time=60.6..60.6 rows=60 loops=1)
                -> Nested loop left join  (cost=13447 rows=0) (actual time=60.2..60.3 rows=504 loops=1)
                    -> Nested loop inner join  (cost=27.2 rows=60) (actual time=0.00933..0.0538 rows=60 loops=1)
                        -> Table scan on pm  (cost=6.25 rows=60) (actual time=0.00533..0.01 rows=60 loops=1)
                        -> Single-row index lookup on m using PRIMARY (MedicationID=pm.MedicationID)  (cost=0.252 rows=1) (actual time=628e-6..646e-6 rows=1 loops=60)
                    -> Index lookup on bb using <auto_key0> (MedicationID=pm.MedicationID, PharmacyID=pm.PharmacyID)  (cost=0.252..225 rows=895) (actual time=1..1 rows=8.4 loops=60)
                        -> Materialize  (cost=0..0 rows=0) (actual time=60.2..60.2 rows=504 loops=1)
                            -> Table scan on <temporary>  (actual time=59.9..59.9 rows=504 loops=1)
                                -> Aggregate using temporary table  (actual time=59.9..59.9 rows=504 loops=1)
                                    -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.0188..14.4 rows=93197 loops=1)
                                        -> Table scan on b  (cost=51.7 rows=504) (actual time=0.012..0.0956 rows=504 loops=1)
                                        -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.00231..0.0221 rows=185 loops=504)

```

## inventory summary (one medication)

```sql
SELECT * FROM vw_inventory_summary WHERE MedicationID = :med
```

```
-> Table scan on vw_inventory_summary  (cost=2.5..2.5 rows=0) (actual time=61..61 rows=1 loops=1)
    -> Materialize  (cost=0..0 rows=0) (actual time=61..61 rows=1 loops=1)
        -> Table scan on <temporary>  (actual time=61..61 rows=1 loops=1)
            -> Aggregate using temporary table  (actual time=61..61 rows=1 loops=1)
                -> Nested loop left join  (cost=224 rows=0) (actual time=61..61 rows=7 loops=1)
                    -> Index lookup on pm using fk_pm_medication (MedicationID='MED003')  (cost=0.35 rows=1) (actual time=0.00342..0.00492 rows=1 loops=1)
                    -> Index lookup on bb using <auto_key0> (MedicationID='MED003', PharmacyID=pm.PharmacyID)  (cost=0.35..313 rows=895) (actual time=61..61 rows=7 loops=1)
                        -> Materialize  (cost=0..0 rows=0) (actual time=61..61 rows=504 loops=1)
                            -> Table scan on <temporary>  (actual time=60.6..60.7 rows=504 loops=1)
                                -> Aggregate using temporary table  (actual time=60.6..60.6 rows=504 loops=1)
                                    -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.012..14.4 rows=93197 loops=1)
                                        -> Table scan on b  (cost=51.7 rows=504) (actual time=0.00608..0.108 rows=504 loops=1)
                                        -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.00234..0.0222 rows=185 loops=504)

```

## FEFO queue (one medication)

```sql
SELECT * FROM vw_fefo_queue WHERE MedicationID = :med ORDER BY FefoRank
```

```
-> Sort: vw_fefo_queue.FefoRank  (cost=2.6..2.6 rows=0) (actual time=3..3 rows=2 loops=1)
    -> Table scan on vw_fefo_queue  (cost=2.5..2.5 rows=0) (actual time=2.99..2.99 rows=2 loops=1)
        -> Materialize  (cost=0..0 rows=0) (actual time=2.99..2.99 rows=2 loops=1)
            -> Window aggregate: row_number() OVER w, sum(e.QuantityOnHand) OVER w, sum(e.QuantityOnHand) OVER w  (actual time=2.93..2.94 rows=2 loops=1)
                -> Sort: e.PharmacyID, e.MedicationID, e.ExpirationDate, b.DateReceived, e.BatchID  (actual time=2.93..2.93 rows=2 loops=1)
                    -> Stream results  (cost=204 rows=414) (actual time=2.91..2.92 rows=2 loops=1)
                        -> Nested loop inner join  (cost=204 rows=414) (actual time=2.91..2.91 rows=2 loops=1)
                            -> Filter: (bb.ExpirationDate > <cache>(cast('2016-11-07 20:55:35' as date)))  (cost=0.144..59.4 rows=414) (actual time=2.91..2.91 rows=2 loops=1)
                                -> Table scan on bb  (cost=2.5..2.5 rows=0) (actual time=2.91..2.91 rows=2 loops=1)
                                    -> Materialize  (cost=0..0 rows=0) (actual time=2.91..2.91 rows=2 loops=1)
                                        -> Filter: (coalesce(`sum(t.QuantityChange)`,0) > 0)  (actual time=2.9..2.9 rows=2 loops=1)
                                            -> Table scan on <temporary>  (actual time=2.9..2.9 rows=7 loops=1)
                                                -> Aggregate using temporary table  (actual time=2.9..2.9 rows=7 loops=1)
                                                    -> Nested loop left join  (cost=150 rows=1243) (actual time=0.0196..0.728 rows=4747 loops=1)
                                                        -> Index lookup on b using fk_batch_medication (MedicationID='MED003')  (cost=2.45 rows=7) (actual time=0.0132..0.0142 rows=7 loops=1)
                                                        -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=5.81 rows=178) (actual time=0.00413..0.0798 rows=678 loops=7)
                            -> Single-row index lookup on b using PRIMARY (BatchID=bb.BatchID)  (cost=0.25 rows=1) (actual time=0.00177..0.00179 rows=1 loops=2)

```

## FEFO eligible (all)

```sql
SELECT * FROM vw_fefo_eligible
```

```
-> Filter: (bb.ExpirationDate > <cache>(cast('2016-11-07 20:55:35' as date)))  (cost=0.138..4103 rows=29818) (actual time=59.4..59.4 rows=108 loops=1)
    -> Table scan on bb  (cost=2.5..2.5 rows=0) (actual time=59.4..59.4 rows=108 loops=1)
        -> Materialize  (cost=0..0 rows=0) (actual time=59.4..59.4 rows=108 loops=1)
            -> Filter: (coalesce(`sum(t.QuantityChange)`,0) > 0)  (actual time=59.3..59.4 rows=108 loops=1)
                -> Table scan on <temporary>  (actual time=59.3..59.4 rows=504 loops=1)
                    -> Aggregate using temporary table  (actual time=59.3..59.3 rows=504 loops=1)
                        -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.01..14.2 rows=93197 loops=1)
                            -> Table scan on b  (cost=51.7 rows=504) (actual time=0.00533..0.0818 rows=504 loops=1)
                            -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.00229..0.0219 rows=185 loops=504)

```

## expiring in 60 days

```sql
SELECT * FROM vw_expiring_60d
```

```
-> Filter: ((bb.ExpirationDate <= <cache>((cast('2016-11-07 20:55:35' as date) + interval 60 day))) and (bb.ExpirationDate > <cache>(cast('2016-11-07 20:55:35' as date))))  (cost=0.213..2115 rows=9938) (actual time=58.6..58.6 rows=1 loops=1)
    -> Table scan on bb  (cost=2.5..2.5 rows=0) (actual time=58.6..58.6 rows=108 loops=1)
        -> Materialize  (cost=0..0 rows=0) (actual time=58.6..58.6 rows=108 loops=1)
            -> Filter: (coalesce(`sum(t.QuantityChange)`,0) > 0)  (actual time=58.5..58.6 rows=108 loops=1)
                -> Table scan on <temporary>  (actual time=58.5..58.5 rows=504 loops=1)
                    -> Aggregate using temporary table  (actual time=58.5..58.5 rows=504 loops=1)
                        -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.011..14.2 rows=93197 loops=1)
                            -> Table scan on b  (cost=51.7 rows=504) (actual time=0.00592..0.0868 rows=504 loops=1)
                            -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.0023..0.0218 rows=185 loops=504)

```

## low stock

```sql
SELECT * FROM vw_low_stock
```

```
-> Filter: ((s.UsableQuantity + coalesce(o.UnitsOnOrder,0)) <= s.ReorderPoint)  (cost=140069 rows=0) (actual time=61.3..61.3 rows=0 loops=1)
    -> Nested loop left join  (cost=140069 rows=0) (actual time=61.3..61.3 rows=60 loops=1)
        -> Table scan on s  (cost=2.5..2.5 rows=0) (actual time=60.5..60.5 rows=60 loops=1)
            -> Materialize  (cost=0..0 rows=0) (actual time=60.5..60.5 rows=60 loops=1)
                -> Table scan on <temporary>  (actual time=60.5..60.5 rows=60 loops=1)
                    -> Aggregate using temporary table  (actual time=60.5..60.5 rows=60 loops=1)
                        -> Nested loop left join  (cost=13447 rows=0) (actual time=60..60.2 rows=504 loops=1)
                            -> Nested loop inner join  (cost=27.2 rows=60) (actual time=0.00904..0.0561 rows=60 loops=1)
                                -> Table scan on pm  (cost=6.25 rows=60) (actual time=0.00483..0.0105 rows=60 loops=1)
                                -> Single-row index lookup on m using PRIMARY (MedicationID=pm.MedicationID)  (cost=0.252 rows=1) (actual time=646e-6..665e-6 rows=1 loops=60)
                            -> Index lookup on bb using <auto_key0> (MedicationID=pm.MedicationID, PharmacyID=pm.PharmacyID)  (cost=0.252..225 rows=895) (actual time=1..1 rows=8.4 loops=60)
                                -> Materialize  (cost=0..0 rows=0) (actual time=60..60 rows=504 loops=1)
                                    -> Table scan on <temporary>  (actual time=59.7..59.7 rows=504 loops=1)
                                        -> Aggregate using temporary table  (actual time=59.7..59.7 rows=504 loops=1)
                                            -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.0116..15.3 rows=93197 loops=1)
                                                -> Table scan on b  (cost=51.7 rows=504) (actual time=0.00646..0.086 rows=504 loops=1)
                                                -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.00231..0.0241 rows=185 loops=504)
        -> Index lookup on o using <auto_key0> (PharmacyID=s.PharmacyID, MedicationID=s.MedicationID)  (cost=0.25..2.61 rows=10.4) (actual time=0.0135..0.0135 rows=0.05 loops=60)
            -> Materialize  (cost=0..0 rows=0) (actual time=0.795..0.795 rows=3 loops=1)
                -> Table scan on <temporary>  (actual time=0.785..0.785 rows=3 loops=1)
                    -> Aggregate using temporary table  (actual time=0.785..0.785 rows=3 loops=1)
                        -> Nested loop inner join  (cost=149 rows=0) (actual time=0.777..0.78 rows=3 loops=1)
                            -> Nested loop inner join  (cost=107 rows=0) (actual time=0.774..0.776 rows=3 loops=1)
                                -> Table scan on l  (cost=2.5..2.5 rows=0) (actual time=0.768..0.768 rows=3 loops=1)
                                    -> Materialize  (cost=0..0 rows=0) (actual time=0.768..0.768 rows=3 loops=1)
                                        -> Filter: (greatest((`cast(poi.PackagesOrdered as signed)` - cast(coalesce(`sum(ri.PackagesReceived)`,0) as signed)),0) > 0)  (actual time=0.761..0.763 rows=3 loops=1)
                                            -> Table scan on <temporary>  (actual time=0.714..0.739 rows=373 loops=1)
                                                -> Aggregate using temporary table  (actual time=0.714..0.714 rows=373 loops=1)
                                                    -> Nested loop left join  (cost=185 rows=419) (actual time=0.0128..0.54 rows=382 loops=1)
                                                        -> Table scan on poi  (cost=38.1 rows=373) (actual time=0.00633..0.0392 rows=373 loops=1)
                                                        -> Index lookup on ri using fk_ri_po_item (POItemID=poi.POItemID)  (cost=0.281 rows=1.12) (actual time=0.00113..0.00126 rows=1.02 loops=373)
                                -> Filter: ((po.ExpectedDate is null) or (po.ExpectedDate >= <cache>((cast('2016-11-07 20:55:35' as date) - interval 30 day))))  (cost=0.25 rows=0.4) (actual time=0.00239..0.00243 rows=1 loops=3)
                                    -> Single-row index lookup on po using PRIMARY (PurchaseOrderID=l.PurchaseOrderID)  (cost=0.25 rows=1) (actual time=0.00135..0.00135 rows=1 loops=3)
                            -> Single-row index lookup on poi using PRIMARY (POItemID=l.POItemID)  (cost=0.251 rows=1) (actual time=0.00124..0.00126 rows=1 loops=3)

```

## PO status (per order)

```sql
SELECT * FROM vw_po_status
```

```
-> Table scan on vw_po_status  (cost=2.5..2.5 rows=0) (actual time=1.3..1.32 rows=262 loops=1)
    -> Materialize  (cost=0..0 rows=0) (actual time=1.3..1.3 rows=262 loops=1)
        -> Table scan on <temporary>  (actual time=1.23..1.25 rows=262 loops=1)
            -> Aggregate using temporary table  (actual time=1.23..1.23 rows=262 loops=1)
                -> Nested loop inner join  (cost=107 rows=0) (actual time=0.802..1.03 rows=373 loops=1)
                    -> Table scan on l  (cost=2.5..2.5 rows=0) (actual time=0.8..0.826 rows=373 loops=1)
                        -> Materialize  (cost=0..0 rows=0) (actual time=0.8..0.8 rows=373 loops=1)
                            -> Table scan on <temporary>  (actual time=0.681..0.709 rows=373 loops=1)
                                -> Aggregate using temporary table  (actual time=0.68..0.68 rows=373 loops=1)
                                    -> Nested loop left join  (cost=185 rows=419) (actual time=0.00708..0.521 rows=382 loops=1)
                                        -> Table scan on poi  (cost=38.1 rows=373) (actual time=0.00367..0.037 rows=373 loops=1)
                                        -> Index lookup on ri using fk_ri_po_item (POItemID=poi.POItemID)  (cost=0.281 rows=1.12) (actual time=0.00109..0.00121 rows=1.02 loops=373)
                    -> Single-row index lookup on po using PRIMARY (PurchaseOrderID=l.PurchaseOrderID)  (cost=0.25 rows=1) (actual time=446e-6..461e-6 rows=1 loops=373)

```

## units on order

```sql
SELECT * FROM vw_units_on_order
```

```
-> Table scan on vw_units_on_order  (cost=2.5..2.5 rows=0) (actual time=0.76..0.76 rows=3 loops=1)
    -> Materialize  (cost=0..0 rows=0) (actual time=0.76..0.76 rows=3 loops=1)
        -> Table scan on <temporary>  (actual time=0.758..0.758 rows=3 loops=1)
            -> Aggregate using temporary table  (actual time=0.758..0.758 rows=3 loops=1)
                -> Nested loop inner join  (cost=149 rows=0) (actual time=0.752..0.755 rows=3 loops=1)
                    -> Nested loop inner join  (cost=107 rows=0) (actual time=0.75..0.752 rows=3 loops=1)
                        -> Table scan on l  (cost=2.5..2.5 rows=0) (actual time=0.748..0.748 rows=3 loops=1)
                            -> Materialize  (cost=0..0 rows=0) (actual time=0.747..0.747 rows=3 loops=1)
                                -> Filter: (greatest((`cast(poi.PackagesOrdered as signed)` - cast(coalesce(`sum(ri.PackagesReceived)`,0) as signed)),0) > 0)  (actual time=0.744..0.745 rows=3 loops=1)
                                    -> Table scan on <temporary>  (actual time=0.698..0.725 rows=373 loops=1)
                                        -> Aggregate using temporary table  (actual time=0.698..0.698 rows=373 loops=1)
                                            -> Nested loop left join  (cost=185 rows=419) (actual time=0.00592..0.537 rows=382 loops=1)
                                                -> Table scan on poi  (cost=38.1 rows=373) (actual time=0.00321..0.0364 rows=373 loops=1)
                                                -> Index lookup on ri using fk_ri_po_item (POItemID=poi.POItemID)  (cost=0.281 rows=1.12) (actual time=0.00113..0.00125 rows=1.02 loops=373)
                        -> Filter: ((po.ExpectedDate is null) or (po.ExpectedDate >= <cache>((cast('2016-11-07 20:55:35' as date) - interval 30 day))))  (cost=0.25 rows=0.4) (actual time=0.00104..0.0011 rows=1 loops=3)
                            -> Single-row index lookup on po using PRIMARY (PurchaseOrderID=l.PurchaseOrderID)  (cost=0.25 rows=1) (actual time=764e-6..778e-6 rows=1 loops=3)
                    -> Single-row index lookup on poi using PRIMARY (POItemID=l.POItemID)  (cost=0.251 rows=1) (actual time=972e-6..986e-6 rows=1 loops=3)

```

## usage 30 days

```sql
SELECT * FROM vw_usage_30d
```

```
-> Table scan on vw_usage_30d  (cost=2.5..2.5 rows=0) (actual time=16.1..16.1 rows=59 loops=1)
    -> Materialize  (cost=0..0 rows=0) (actual time=16.1..16.1 rows=59 loops=1)
        -> Table scan on <temporary>  (actual time=16.1..16.1 rows=59 loops=1)
            -> Aggregate using temporary table  (actual time=16.1..16.1 rows=59 loops=1)
                -> Nested loop inner join  (cost=1978 rows=706) (actual time=0.511..13.7 rows=7021 loops=1)
                    -> Filter: (t.TransactionType = 'DISPENSE')  (cost=1554 rows=706) (actual time=0.498..7.73 rows=7021 loops=1)
                        -> Index range scan on t using ix_txn_time over ('2016-10-08 20:55:35' < TransactionTimestamp <= '2016-11-07 20:55:35'), with index condition: ((t.TransactionTimestamp > <cache>(('2016-11-07 20:55:35' - interval 30 day))) and (t.TransactionTimestamp <= '2016-11-07 20:55:35'))  (cost=1554 rows=7064) (actual time=0.497..7.26 rows=7064 loops=1)
                    -> Single-row index lookup on b using PRIMARY (BatchID=t.BatchID)  (cost=0.25 rows=1) (actual time=748e-6..763e-6 rows=1 loops=7021)

```

## reorder suggestion

```sql
SELECT * FROM vw_reorder_suggestion
```

```
-> Nested loop left join  (cost=1.92e+6 rows=0) (actual time=77.7..77.8 rows=60 loops=1)
    -> Nested loop left join  (cost=138143 rows=0) (actual time=61.1..61.2 rows=60 loops=1)
        -> Nested loop inner join  (cost=12084 rows=0) (actual time=60.3..60.3 rows=60 loops=1)
            -> Table scan on m  (cost=6.25 rows=60) (actual time=0.00221..0.00984 rows=60 loops=1)
            -> Index lookup on s using <auto_key0> (MedicationID=m.MedicationID)  (cost=0.252..203 rows=805) (actual time=1..1 rows=1 loops=60)
                -> Materialize  (cost=0..0 rows=0) (actual time=60.3..60.3 rows=60 loops=1)
                    -> Table scan on <temporary>  (actual time=60.2..60.2 rows=60 loops=1)
                        -> Aggregate using temporary table  (actual time=60.2..60.2 rows=60 loops=1)
                            -> Nested loop left join  (cost=13447 rows=0) (actual time=59.7..59.9 rows=504 loops=1)
                                -> Nested loop inner join  (cost=27.2 rows=60) (actual time=0.00483..0.0576 rows=60 loops=1)
                                    -> Table scan on pm  (cost=6.25 rows=60) (actual time=0.00292..0.00908 rows=60 loops=1)
                                    -> Single-row index lookup on m using PRIMARY (MedicationID=pm.MedicationID)  (cost=0.252 rows=1) (actual time=697e-6..714e-6 rows=1 loops=60)
                                -> Index lookup on bb using <auto_key0> (MedicationID=pm.MedicationID, PharmacyID=pm.PharmacyID)  (cost=0.252..225 rows=895) (actual time=0.996..0.997 rows=8.4 loops=60)
                                    -> Materialize  (cost=0..0 rows=0) (actual time=59.7..59.7 rows=504 loops=1)
                                        -> Table scan on <temporary>  (actual time=59.4..59.5 rows=504 loops=1)
                                            -> Aggregate using temporary table  (actual time=59.4..59.4 rows=504 loops=1)
                                                -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.00875..14.4 rows=93197 loops=1)
                                                    -> Table scan on b  (cost=51.7 rows=504) (actual time=0.0045..0.12 rows=504 loops=1)
                                                    -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.00234..0.0222 rows=185 loops=504)
        -> Index lookup on o using <auto_key0> (PharmacyID=s.PharmacyID, MedicationID=m.MedicationID)  (cost=0.25..2.61 rows=10.4) (actual time=0.0144..0.0144 rows=0.05 loops=60)
            -> Materialize  (cost=0..0 rows=0) (actual time=0.847..0.847 rows=3 loops=1)
                -> Table scan on <temporary>  (actual time=0.839..0.839 rows=3 loops=1)
                    -> Aggregate using temporary table  (actual time=0.838..0.838 rows=3 loops=1)
                        -> Nested loop inner join  (cost=149 rows=0) (actual time=0.83..0.834 rows=3 loops=1)
                            -> Nested loop inner join  (cost=107 rows=0) (actual time=0.827..0.829 rows=3 loops=1)
                                -> Table scan on l  (cost=2.5..2.5 rows=0) (actual time=0.82..0.82 rows=3 loops=1)
                                    -> Materialize  (cost=0..0 rows=0) (actual time=0.82..0.82 rows=3 loops=1)
                                        -> Filter: (greatest((`cast(poi.PackagesOrdered as signed)` - cast(coalesce(`sum(ri.PackagesReceived)`,0) as signed)),0) > 0)  (actual time=0.813..0.815 rows=3 loops=1)
                                            -> Table scan on <temporary>  (actual time=0.763..0.791 rows=373 loops=1)
                                                -> Aggregate using temporary table  (actual time=0.763..0.763 rows=373 loops=1)
                                                    -> Nested loop left join  (cost=185 rows=419) (actual time=0.013..0.581 rows=382 loops=1)
                                                        -> Table scan on poi  (cost=38.1 rows=373) (actual time=0.00671..0.0417 rows=373 loops=1)
                                                        -> Index lookup on ri using fk_ri_po_item (POItemID=poi.POItemID)  (cost=0.281 rows=1.12) (actual time=0.00122..0.00135 rows=1.02 loops=373)
                                -> Filter: ((po.ExpectedDate is null) or (po.ExpectedDate >= <cache>((cast('2016-11-07 20:55:35' as date) - interval 30 day))))  (cost=0.25 rows=0.4) (actual time=0.00267..0.00272 rows=1 loops=3)
                                    -> Single-row index lookup on po using PRIMARY (PurchaseOrderID=l.PurchaseOrderID)  (cost=0.25 rows=1) (actual time=0.00162..0.00164 rows=1 loops=3)
                            -> Single-row index lookup on poi using PRIMARY (POItemID=l.POItemID)  (cost=0.251 rows=1) (actual time=0.0015..0.00151 rows=1 loops=3)
    -> Index lookup on u using <auto_key0> (PharmacyID=s.PharmacyID, MedicationID=m.MedicationID)  (cost=0.25..3.53 rows=14.1) (actual time=0.276..0.276 rows=0.983 loops=60)
        -> Materialize  (cost=0..0 rows=0) (actual time=16.5..16.5 rows=59 loops=1)
            -> Table scan on <temporary>  (actual time=16.5..16.5 rows=59 loops=1)
                -> Aggregate using temporary table  (actual time=16.5..16.5 rows=59 loops=1)
                    -> Nested loop inner join  (cost=1978 rows=706) (actual time=0.579..13.9 rows=7021 loops=1)
                        -> Filter: (t.TransactionType = 'DISPENSE')  (cost=1554 rows=706) (actual time=0.574..7.87 rows=7021 loops=1)
                            -> Index range scan on t using ix_txn_time over ('2016-10-08 20:55:35' < TransactionTimestamp <= '2016-11-07 20:55:35'), with index condition: ((t.TransactionTimestamp > <cache>(('2016-11-07 20:55:35' - interval 30 day))) and (t.TransactionTimestamp <= '2016-11-07 20:55:35'))  (cost=1554 rows=7064) (actual time=0.573..7.4 rows=7064 loops=1)
                        -> Single-row index lookup on b using PRIMARY (BatchID=t.BatchID)  (cost=0.25 rows=1) (actual time=751e-6..765e-6 rows=1 loops=7021)

```

## inventory turnover

```sql
SELECT * FROM vw_inventory_turnover
```

```
-> Nested loop left join  (cost=134388 rows=0) (actual time=75.9..76 rows=60 loops=1)
    -> Table scan on s  (cost=2.5..2.5 rows=0) (actual time=59.8..59.8 rows=60 loops=1)
        -> Materialize  (cost=0..0 rows=0) (actual time=59.8..59.8 rows=60 loops=1)
            -> Table scan on <temporary>  (actual time=59.8..59.8 rows=60 loops=1)
                -> Aggregate using temporary table  (actual time=59.8..59.8 rows=60 loops=1)
                    -> Nested loop left join  (cost=13447 rows=0) (actual time=59.3..59.5 rows=504 loops=1)
                        -> Nested loop inner join  (cost=27.2 rows=60) (actual time=0.00529..0.0553 rows=60 loops=1)
                            -> Table scan on pm  (cost=6.25 rows=60) (actual time=0.00333..0.00846 rows=60 loops=1)
                            -> Single-row index lookup on m using PRIMARY (MedicationID=pm.MedicationID)  (cost=0.252 rows=1) (actual time=664e-6..683e-6 rows=1 loops=60)
                        -> Index lookup on bb using <auto_key0> (MedicationID=pm.MedicationID, PharmacyID=pm.PharmacyID)  (cost=0.252..225 rows=895) (actual time=0.989..0.99 rows=8.4 loops=60)
                            -> Materialize  (cost=0..0 rows=0) (actual time=59.3..59.3 rows=504 loops=1)
                                -> Table scan on <temporary>  (actual time=59..59 rows=504 loops=1)
                                    -> Aggregate using temporary table  (actual time=59..59 rows=504 loops=1)
                                        -> Nested loop left join  (cost=10649 rows=89465) (actual time=0.00946..14.3 rows=93197 loops=1)
                                            -> Table scan on b  (cost=51.7 rows=504) (actual time=0.00488..0.0825 rows=504 loops=1)
                                            -> Covering index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID)  (cost=3.31 rows=178) (actual time=0.00232..0.0221 rows=185 loops=504)
    -> Index lookup on u using <auto_key0> (PharmacyID=s.PharmacyID, MedicationID=s.MedicationID)  (cost=0.25..2.5 rows=10) (actual time=0.269..0.269 rows=0.983 loops=60)
        -> Materialize  (cost=0..0 rows=0) (actual time=16.1..16.1 rows=59 loops=1)
            -> Table scan on <temporary>  (actual time=16.1..16.1 rows=59 loops=1)
                -> Aggregate using temporary table  (actual time=16.1..16.1 rows=59 loops=1)
                    -> Nested loop inner join  (cost=1978 rows=706) (actual time=0.536..13.7 rows=7021 loops=1)
                        -> Filter: (t.TransactionType = 'DISPENSE')  (cost=1554 rows=706) (actual time=0.533..7.8 rows=7021 loops=1)
                            -> Index range scan on t using ix_txn_time over ('2016-10-08 20:55:35' < TransactionTimestamp <= '2016-11-07 20:55:35'), with index condition: ((t.TransactionTimestamp > <cache>(('2016-11-07 20:55:35' - interval 30 day))) and (t.TransactionTimestamp <= '2016-11-07 20:55:35'))  (cost=1554 rows=7064) (actual time=0.532..7.33 rows=7064 loops=1)
                        -> Single-row index lookup on b using PRIMARY (BatchID=t.BatchID)  (cost=0.25 rows=1) (actual time=743e-6..758e-6 rows=1 loops=7021)

```

## movements of a medication, last 30 days

```sql
SELECT * FROM vw_transaction_detail WHERE MedicationID = :med AND TransactionTimestamp >= '2016-10-08'
```

```
-> Nested loop inner join  (cost=1180 rows=1243) (actual time=0.398..0.883 rows=394 loops=1)
    -> Index lookup on b using fk_batch_medication (MedicationID='MED003')  (cost=2.45 rows=7) (actual time=0.0158..0.0168 rows=7 loops=1)
    -> Index lookup on t using ix_txn_batch_time_qty (BatchID=b.BatchID), with index condition: (t.TransactionTimestamp >= TIMESTAMP'2016-10-08 00:00:00')  (cost=44.7 rows=178) (actual time=0.0573..0.122 rows=56.3 loops=7)

```

## movements of one lot

```sql
SELECT * FROM InventoryTransaction WHERE BatchID = :batch ORDER BY TransactionTimestamp
```

```
-> Index lookup on InventoryTransaction using ix_txn_batch_time_qty (BatchID='BAT00007')  (cost=356 rows=1018) (actual time=0.111..1.17 rows=1018 loops=1)

```

## movements of one prescription

```sql
SELECT * FROM InventoryTransaction WHERE RxNumber = :rx
```

```
-> Index lookup on InventoryTransaction using ix_txn_rx (RxNumber='RX0039885')  (cost=0.35 rows=1) (actual time=0.0045..0.00467 rows=1 loops=1)

```

## dispenses of one day

```sql
SELECT * FROM InventoryTransaction WHERE TransactionType = 'DISPENSE' AND TransactionTimestamp >= '2016-06-01' AND TransactionTimestamp < '2016-06-02'
```

```
-> Index range scan on InventoryTransaction using ix_txn_type_time over (TransactionType = 'DISPENSE' AND '2016-06-01 00:00:00' <= TransactionTimestamp < '2016-06-02 00:00:00'), with index condition: ((InventoryTransaction.TransactionType = 'DISPENSE') and (InventoryTransaction.TransactionTimestamp >= TIMESTAMP'2016-06-01 00:00:00') and (InventoryTransaction.TransactionTimestamp < TIMESTAMP'2016-06-02 00:00:00'))  (cost=129 rows=287) (actual time=0.0331..0.333 rows=287 loops=1)

```

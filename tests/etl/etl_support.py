"""Helpers for the workbook tests: a small valid workbook and access to scripts/."""
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from workbook_etl.mapping import SHEETS  # noqa: E402

D = datetime


def valid_rows() -> dict[str, list[dict]]:
    """A tiny workbook that satisfies every rule. Two order lines (POI000002, POI000003) are still open."""
    return {
        "Medication": [
            dict(Medication_ID="MED001", NDC_Number="SYN-1", Generic_Name="Amoxicillin", Strength="500 mg",
                 Dosage_Form="Capsule", Manufacturer="Acme", Inventory_UOM="CAPSULE", Package_Size=5,
                 Package_Description="Box of 5", Reorder_Point=10, Target_Days_On_Hand=30),
            dict(Medication_ID="MED002", NDC_Number="SYN-2", Generic_Name="Lisinopril", Strength="10 mg",
                 Dosage_Form="Tablet", Manufacturer="Beta", Inventory_UOM="TABLET", Package_Size=30,
                 Package_Description="Bottle of 30", Reorder_Point=5, Target_Days_On_Hand=30),
        ],
        "Pharmacy_Location": [
            dict(Location_ID="LOC001", Location_Name="Pharmacy", Location_Type="Retail Pharmacy",
                 City="Bessemer", State="AL", ZIP_Code="35020"),
        ],
        "Supplier": [
            dict(Supplier_ID="SUP001", Supplier_Name="Sup One", Contact_Name="A B", Phone="205-555-0101",
                 Email="a@x.example", City="Birmingham", State="AL", Supplier_Type="SECONDARY",
                 Standard_Lead_Time_Days=2),
            dict(Supplier_ID="SUP002", Supplier_Name="Sup Two", Contact_Name="C D", Phone="205-555-0102",
                 Email="b@x.example", City="Birmingham", State="AL", Supplier_Type="PRIMARY WHOLESALER",
                 Standard_Lead_Time_Days=1),
        ],
        "Employee": [
            dict(Employee_ID="EMP001", First_Name="Wade", Last_Name="H.", Role="Owner/Pharmacist"),
            dict(Employee_ID="EMP002", First_Name="Jared", Last_Name="B.", Role="Inventory Manager"),
        ],
        "Purchase_Order": [
            dict(Purchase_Order_ID="PO00001", Supplier_ID="SUP001", Order_Date=D(2015, 11, 3),
                 Expected_Date=D(2015, 11, 5), Ordered_By_Employee_ID="EMP001"),
            dict(Purchase_Order_ID="PO00002", Supplier_ID="SUP002", Order_Date=D(2015, 11, 10),
                 Expected_Date=D(2015, 11, 11), Ordered_By_Employee_ID="EMP001"),
        ],
        "Purchase_Order_Item": [
            dict(PO_Item_ID="POI000001", Purchase_Order_ID="PO00001", Line_Number=1, Medication_ID="MED001",
                 Packages_Ordered=10, Package_Size=5, Unit_Cost=1.25),
            dict(PO_Item_ID="POI000002", Purchase_Order_ID="PO00001", Line_Number=2, Medication_ID="MED002",
                 Packages_Ordered=4, Package_Size=30, Unit_Cost=0.5),
            dict(PO_Item_ID="POI000003", Purchase_Order_ID="PO00002", Line_Number=1, Medication_ID="MED001",
                 Packages_Ordered=3, Package_Size=5, Unit_Cost=1.3),
        ],
        "Receipt": [
            dict(Receipt_ID="RCV00001", Purchase_Order_ID="PO00001", Receipt_Timestamp=D(2015, 11, 4, 10, 20),
                 Received_By_Employee_ID="EMP002"),
        ],
        "Receipt_Item": [
            dict(Receipt_Item_ID="RCI000001", Receipt_ID="RCV00001", PO_Item_ID="POI000001", Packages_Received=10),
        ],
        "Inventory_Batch": [
            dict(Batch_ID="BAT00001", Medication_ID="MED001", Location_ID="LOC001", Supplier_ID="SUP001",
                 Receipt_Item_ID=None, Lot_Number="LOT1", Date_Received=D(2015, 10, 19),
                 Expiration_Date=D(2017, 1, 1), Unit_Cost=1.0),
            dict(Batch_ID="BAT00002", Medication_ID="MED001", Location_ID="LOC001", Supplier_ID="SUP001",
                 Receipt_Item_ID="RCI000001", Lot_Number="LOT2", Date_Received=D(2015, 11, 4),
                 Expiration_Date=D(2017, 6, 1), Unit_Cost=1.25),
        ],
        "Inventory_Transaction": [
            dict(Transaction_ID="TXN0000001", Batch_ID="BAT00001", Transaction_Type="OPENING_BALANCE",
                 Quantity_Change=100, Transaction_Timestamp=D(2015, 10, 19, 7, 0), Rx_Number=None,
                 Employee_ID="EMP001"),
            dict(Transaction_ID="TXN0000002", Batch_ID="BAT00002", Transaction_Type="RECEIPT",
                 Quantity_Change=50, Transaction_Timestamp=D(2015, 11, 4, 10, 20), Rx_Number=None,
                 Employee_ID="EMP002"),
            dict(Transaction_ID="TXN0000003", Batch_ID="BAT00001", Transaction_Type="DISPENSE",
                 Quantity_Change=-30, Transaction_Timestamp=D(2015, 11, 5, 9, 0), Rx_Number="RX0000001",
                 Employee_ID="EMP001"),
        ],
        "Scenario_Metadata": [
            dict(Medication_ID="MED001", Scenario_Tag="DEMO", Scenario_Description="A demo scenario"),
        ],
    }


def to_frames(rows) -> dict[str, pd.DataFrame]:
    frames = {}
    for name, records in rows.items():
        columns = SHEETS[name].source_columns
        frames[name] = pd.DataFrame(records, columns=columns, dtype=object)
    return frames

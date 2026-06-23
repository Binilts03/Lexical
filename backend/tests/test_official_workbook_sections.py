from __future__ import annotations

from openpyxl import Workbook

from app.application.official_workbook_sections import (
    write_additional_disclosure_notes_sheet,
    write_official_workbook_note_sections,
)


def test_additional_disclosure_sheet_accepts_partial_note_dictionary() -> None:
    workbook = Workbook()

    write_additional_disclosure_notes_sheet(
        workbook,
        {
            "note_28": {
                "title": "Related Party Disclosures",
                "related_party_details": {
                    "applicable": True,
                    "parties": [{"name": "Ram Kumar", "relationship": "Proprietor"}],
                    "transactions": [
                        {
                            "party_name": "Ram Kumar",
                            "nature": "Capital introduced",
                            "amount_cy": 25000,
                        }
                    ],
                },
            }
        },
    )

    assert "Notes 27 to 30" in workbook.sheetnames
    sheet = workbook["Notes 27 to 30"]
    assert sheet["A3"].value == "Note - 28 Related Party Disclosures"
    assert sheet["A5"].value == "Ram Kumar"


def test_official_workbook_sections_write_source_backed_note_cells() -> None:
    workbook = Workbook()
    workbook.active.title = "Notes to BS 4 to 6"
    workbook.create_sheet("Notes to BS 7 to 10")
    workbook.create_sheet("Notes to BS 11")
    workbook.create_sheet("Notes to BS 12 to 18")
    workbook.create_sheet("Notes to P & L 19 to 26")

    write_official_workbook_note_sections(
        workbook,
        {
            "note_4": {
                "categories": {
                    "capital_reserve": 100,
                    "revaluation_reserve": 200,
                    "general_reserve": 300,
                    "revenue_reserve": 400,
                    "undistributed_surplus": 500,
                    "others": 600,
                }
            },
            "note_5": {
                "borrowings": [
                    {
                        "classification": "long_term",
                        "security_status": "secured",
                        "borrowing_kind": "term_loan",
                        "lender_type": "banks",
                        "amount_cy": 1000,
                    },
                    {
                        "classification": "short_term",
                        "security_status": "secured",
                        "borrowing_kind": "loan_repayable_on_demand",
                        "lender_type": "other_parties",
                        "amount_cy": 2000,
                    },
                    {
                        "classification": "long_term",
                        "security_status": "unsecured",
                        "borrowing_kind": "finance_lease_obligation",
                        "lender_type": "other_parties",
                        "amount_cy": 3000,
                    },
                ]
            },
            "note_6": {
                "deferred_tax_assets": {
                    "expenses_allowable_on_payment": {
                        "opening_cy": 100,
                        "closing_cy": 150,
                    },
                    "provision_for_doubtful_debts": {
                        "opening_cy": 200,
                        "closing_cy": 250,
                    },
                    "depreciation_timing_difference": {
                        "opening_cy": 300,
                        "closing_cy": 350,
                    },
                    "others": {
                        "opening_cy": 400,
                        "closing_cy": 450,
                    },
                },
                "deferred_tax_liabilities": {
                    "depreciation_timing_difference": {
                        "opening_cy": 500,
                        "closing_cy": 550,
                    },
                    "others": {
                        "opening_cy": 600,
                        "closing_cy": 650,
                    },
                },
            },
            "note_7": {
                "categories": {
                    "advances_from_customers": 700,
                    "others": 800,
                }
            },
            "note_8": {
                "buckets": {
                    "long_term": {
                        "gratuity": 100,
                        "leave_encashment": 200,
                        "income_tax": 300,
                        "warranties": 400,
                        "sales_return": 500,
                        "others": 600,
                    },
                    "short_term": {
                        "gratuity": 700,
                        "leave_encashment": 800,
                        "income_tax": 900,
                        "warranties": 1000,
                        "sales_return": 1100,
                        "others": 1200,
                    },
                }
            },
            "note_9": {
                "total_cy": 0,
                "trade_payables": {},
                "msmed_details": {},
            },
            "note_10": {
                "categories": {
                    "current_maturities_of_long_term_debt": 4000,
                    "interest_accrued_but_not_due": 500,
                    "interest_accrued_and_due": 600,
                    "income_received_in_advance": 700,
                    "unearned_revenue": 800,
                    "gst_payable": 3000,
                    "tds_payable": 900,
                    "other_payables": 1000,
                }
            },
            "note_11": {
                "tangible_assets": {
                    "plant_and_equipment": {
                        "gross_block_opening_cy": 10000,
                        "gross_block_additions_cy": 5000,
                        "gross_block_deductions_cy": 1000,
                        "gross_block_closing_cy": 14000,
                        "depn_opening_cy": 2000,
                        "depn_charge_cy": 1000,
                        "depn_deductions_cy": 500,
                        "depn_closing_cy": 2500,
                        "net_block_cy": 11500,
                    },
                    "total": {
                        "gross_block_opening_cy": 10000,
                        "gross_block_additions_cy": 5000,
                        "gross_block_deductions_cy": 1000,
                        "gross_block_closing_cy": 14000,
                        "depn_opening_cy": 2000,
                        "depn_charge_cy": 1000,
                        "depn_deductions_cy": 500,
                        "depn_closing_cy": 2500,
                        "net_block_cy": 11500,
                    },
                },
                "intangible_assets": {
                    "computer_software": {
                        "gross_block_opening_cy": 4000,
                        "gross_block_additions_cy": 2000,
                        "gross_block_deductions_cy": 0,
                        "gross_block_closing_cy": 6000,
                        "depn_opening_cy": 500,
                        "depn_charge_cy": 700,
                        "depn_deductions_cy": 0,
                        "depn_closing_cy": 1200,
                        "net_block_cy": 4800,
                    },
                    "total": {
                        "gross_block_opening_cy": 4000,
                        "gross_block_additions_cy": 2000,
                        "gross_block_deductions_cy": 0,
                        "gross_block_closing_cy": 6000,
                        "depn_opening_cy": 500,
                        "depn_charge_cy": 700,
                        "depn_deductions_cy": 0,
                        "depn_closing_cy": 1200,
                        "net_block_cy": 4800,
                    },
                },
                "cwip": {
                    "opening_cy": 100,
                    "additions_cy": 200,
                    "capitalized_cy": 50,
                },
                "intangible_assets_under_development": {
                    "opening_cy": 300,
                    "additions_cy": 400,
                    "capitalized_cy": 100,
                },
            },
            "note_12": {
                "investments": [
                    {
                        "section": "non_current",
                        "quotation": "quoted",
                        "category": "mutual_funds",
                        "book_value_cy": 1000,
                        "provision_for_diminution_cy": 100,
                    },
                    {
                        "section": "non_current",
                        "quotation": "unquoted",
                        "category": "equity_instruments",
                        "book_value_cy": 2000,
                        "provision_for_diminution_cy": 200,
                    },
                    {
                        "section": "current",
                        "quotation": "quoted",
                        "category": "debentures_bonds",
                        "book_value_cy": 3000,
                        "provision_for_diminution_cy": 0,
                    },
                    {
                        "section": "current",
                        "quotation": "unquoted",
                        "category": "other_entities",
                        "book_value_cy": 4000,
                        "provision_for_diminution_cy": 0,
                    },
                ],
                "aggregate_disclosures": {
                    "quoted_market_value_cy": 3500,
                    "quoted_amount_cy": 4000,
                    "provision_for_diminution_cy": 300,
                },
            },
            "note_13": {
                "buckets": {
                    "long_term_secured": {
                        "capital_advances": 100,
                        "partners_or_relatives": 200,
                        "prepaid_expenses": 300,
                    },
                    "short_term_secured": {
                        "advance_tax_tds": 400,
                        "gst_input_credit": 500,
                    },
                    "long_term_unsecured": {
                        "security_deposits": 600,
                        "government_balances": 700,
                    },
                    "short_term_unsecured": {
                        "others": 800,
                    },
                }
            },
            "note_14": {
                "categories": {
                    "security_deposits": 900,
                    "prepaid_expenses": 1000,
                    "others": 1100,
                }
            },
            "note_15": {"inventory_breakup": {"categories": {}}},
            "note_16": {"ageing": {"sections": {}}},
            "note_17": {
                "cash_and_cash_equivalents": {
                    "categories": {
                        "current_accounts": 1100,
                        "cash_credit_debit_balance": 1200,
                        "fixed_deposits_less_than_three_months": 1300,
                        "cheques_drafts_on_hand": 1400,
                        "cash_on_hand": 1500,
                    }
                },
                "other_bank_balances": {
                    "categories": {
                        "earmarked_deposits": 2100,
                        "deposits_more_than_three_months": 2200,
                        "margin_money_or_lien_deposits": 2300,
                        "others": 2400,
                    }
                },
            },
            "note_18": {
                "categories": {
                    "interest_accrued_but_not_due": 3100,
                    "interest_accrued_and_due": 3200,
                    "insurance_claim_receivable": 3300,
                }
            },
            "note_19": {
                "categories": {
                    "sale_of_products": 10000,
                    "sale_of_services": 2000,
                    "grants_donations": 300,
                    "other_operating_revenue": 400,
                },
                "excise_duty_cy": 500,
            },
            "note_20": {
                "categories": {
                    "interest_income": 600,
                    "dividend_income": 700,
                    "gain_on_sale_of_investments": 800,
                    "others": 900,
                }
            },
            "note_21": {
                "material_consumed": {
                    "raw_material": {
                        "opening_inventory_cy": 1000,
                        "purchases_cy": 5000,
                        "closing_inventory_cy": 800,
                    },
                    "packing_material": {
                        "opening_inventory_cy": 200,
                        "purchases_cy": 300,
                        "closing_inventory_cy": 100,
                    },
                    "other_materials": {
                        "opening_inventory_cy": 400,
                        "purchases_cy": 600,
                        "closing_inventory_cy": 200,
                    },
                },
                "purchases_of_stock_in_trade": {
                    "categories": {"stock_in_trade": 4500}
                },
            },
            "note_22": {
                "inventories": {
                    "opening": {
                        "stock_in_trade": 100,
                        "work_in_progress": 200,
                        "finished_goods": 300,
                    },
                    "closing": {
                        "stock_in_trade": 400,
                        "work_in_progress": 500,
                        "finished_goods": 600,
                    },
                }
            },
            "note_23": {
                "categories": {
                    "salaries_wages_bonus": 1000,
                    "provident_and_other_funds": 200,
                    "gratuity": 300,
                    "staff_welfare": 400,
                    "contract_labour": 500,
                }
            },
            "note_24": {
                "categories": {
                    "bank_loans_interest": 100,
                    "finance_lease_interest": 200,
                    "owners_capital_interest": 300,
                    "other_borrowing_costs": 400,
                    "foreign_exchange_finance_cost": 500,
                }
            },
            "note_25": {
                "categories": {
                    "tangible_assets": 1000,
                    "intangible_assets": 2000,
                }
            },
            "note_26": {
                "categories": {
                    "stores_and_spares": 10,
                    "power_and_fuel": 20,
                    "rent": 30,
                    "repairs_buildings": 40,
                    "repairs_machinery": 50,
                    "insurance": 60,
                    "rates_and_taxes": 70,
                    "labour_charges": 80,
                    "travelling": 90,
                    "auditors_remuneration": 100,
                    "printing_stationery": 110,
                    "communication": 120,
                    "legal_professional": 130,
                    "advertisement_publicity": 140,
                    "business_promotion": 150,
                    "commission": 160,
                    "clearing_forwarding": 170,
                    "loss_on_sale_of_ppe": 180,
                    "foreign_exchange_loss": 190,
                    "forward_contract_loss": 200,
                    "loss_on_sale_of_investments": 210,
                    "investment_diminution_provision": 220,
                    "doubtful_debts_provision": 230,
                    "miscellaneous": 240,
                }
            },
        },
    )

    note_4_to_6 = workbook["Notes to BS 4 to 6"]
    assert note_4_to_6["B7"].value == "Reserves and surplus"
    assert note_4_to_6["G8"].value == 100
    assert note_4_to_6["G10"].value == 1300
    assert note_4_to_6["G12"].value == "=SUM(G8:G11)"
    assert note_4_to_6["B15"].value == "Borrowings"
    assert note_4_to_6["G19"].value == 1000
    assert note_4_to_6["J24"].value == 2000
    assert note_4_to_6["G43"].value == 3000
    assert note_4_to_6["G47"].value == "=G30+G45"
    assert note_4_to_6["J47"].value == "=J30+J45"
    assert note_4_to_6["B54"].value == "Deferred tax liabilities/(asset) (Net)"
    assert note_4_to_6["E56"].value == 100
    assert note_4_to_6["G56"].value == "=I56-E56"
    assert note_4_to_6["I56"].value == 150
    assert note_4_to_6["E62"].value == 500
    assert note_4_to_6["G62"].value == "=E62-I62"
    assert note_4_to_6["I62"].value == 550
    assert note_4_to_6["I66"].value == "=I64-I60"

    note_7_to_10 = workbook["Notes to BS 7 to 10"]
    assert note_7_to_10["B6"].value == "Other long-term liabilities "
    assert note_7_to_10["F7"].value == 700
    assert note_7_to_10["F8"].value == 800
    assert note_7_to_10["F9"].value == "=SUM(F7:F8)"
    assert note_7_to_10["B11"].value == "Provisions"
    assert note_7_to_10["C14"].value == 100
    assert note_7_to_10["C19"].value == 900
    assert note_7_to_10["F14"].value == 700
    assert note_7_to_10["F19"].value == 2100
    assert note_7_to_10["F21"].value == "=SUM(F13:F20)"
    assert note_7_to_10["B39"].value == "Other current liabilities"
    assert note_7_to_10["F40"].value == 4000
    assert note_7_to_10["F41"].value == 500
    assert note_7_to_10["F45"].value == 3000
    assert note_7_to_10["F48"].value == "=SUM(F40:F47)"

    note_11 = workbook["Notes to BS 11"]
    assert note_11["B5"].value == (
        "Property, Plant and Equipment and Intangible Assets (owned assets)"
    )
    assert note_11["C6"].value == "TANGIBLE ASSETS"
    assert note_11["E9"].value == 10000
    assert note_11["E15"].value == 14000
    assert note_11["E24"].value == 2500
    assert note_11["E28"].value == 11500
    assert note_11["J28"].value == 11500
    assert note_11["C32"].value == "INTANGIBLE ASSETS"
    assert note_11["E35"].value == 4000
    assert note_11["E50"].value == 1200
    assert note_11["E54"].value == 4800
    assert note_11["L54"].value == 4800
    assert note_11["D59"].value == 100
    assert note_11["D62"].value == "=D59+D60-D61"
    assert note_11["K59"].value == 300
    assert note_11["K62"].value == "=K59+K60-K61"

    note_12_to_18 = workbook["Notes to BS 12 to 18"]
    assert note_12_to_18["B158"].value == "Cash and Bank Balances"
    assert note_12_to_18["I160"].value == 1100
    assert note_12_to_18["I165"].value == 1500
    assert note_12_to_18["I166"].value == "=SUM(I160:I165)"
    assert note_12_to_18["I170"].value == 2100
    assert note_12_to_18["I173"].value == 2400
    assert note_12_to_18["I175"].value == "=I166+I174"
    assert note_12_to_18["B177"].value == "Other current assets"
    assert note_12_to_18["I180"].value == 3100
    assert note_12_to_18["I181"].value == 3200
    assert note_12_to_18["I182"].value == "=SUM(I180:I181)"
    assert note_12_to_18["B5"].value == "Investments - Non Current and Current"
    assert note_12_to_18["G17"].value == 1000
    assert note_12_to_18["G9"].value == -100
    assert note_12_to_18["G30"].value == 2000
    assert note_12_to_18["G24"].value == -200
    assert note_12_to_18["G58"].value == 3000
    assert note_12_to_18["G70"].value == 4000
    assert note_12_to_18["G73"].value == "=G61+G71"
    assert note_12_to_18["G75"].value == 3500
    assert note_12_to_18["B80"].value == "Loans and advances"
    assert note_12_to_18["F84"].value == 100
    assert note_12_to_18["F88"].value == 200
    assert note_12_to_18["I96"].value == 500
    assert note_12_to_18["F118"].value == 600
    assert note_12_to_18["I111"].value == 800
    assert note_12_to_18["F123"].value == "=F100+F121"
    assert note_12_to_18["B125"].value == "Other non-current assets"
    assert note_12_to_18["I126"].value == 900
    assert note_12_to_18["I129"].value == "=SUM(I126:I128)"

    profit_and_loss_notes = workbook["Notes to P & L 19 to 26"]
    assert profit_and_loss_notes["B5"].value == "Revenue from operations"
    assert profit_and_loss_notes["E6"].value == 10000
    assert profit_and_loss_notes["E11"].value == 500
    assert profit_and_loss_notes["E12"].value == "=E10-E11"
    assert profit_and_loss_notes["B14"].value == "Other income"
    assert profit_and_loss_notes["E15"].value == 600
    assert profit_and_loss_notes["E19"].value == "=SUM(E15:E18)"
    assert profit_and_loss_notes["B21"].value == (
        "Cost of Material consumed Delete whatever is not applicable)"
    )
    assert profit_and_loss_notes["E24"].value == 1000
    assert profit_and_loss_notes["E26"].value == -800
    assert profit_and_loss_notes["E40"].value == "=E39+E33+E27"
    assert profit_and_loss_notes["E45"].value == 4500
    assert profit_and_loss_notes["E48"].value == "=SUM(E45:E47)"
    assert profit_and_loss_notes["B50"].value == (
        "Changes in inventories of finished goods, work in progress and stock-in trade"
    )
    assert profit_and_loss_notes["E53"].value == 100
    assert profit_and_loss_notes["E58"].value == 400
    assert profit_and_loss_notes["E63"].value == "=E56-E61"
    assert profit_and_loss_notes["B66"].value == "Employee benefits expense"
    assert profit_and_loss_notes["E68"].value == 1500
    assert profit_and_loss_notes["E72"].value == "=SUM(E68:E71)"
    assert profit_and_loss_notes["B74"].value == "Finance cost"
    assert profit_and_loss_notes["E76"].value == 100
    assert profit_and_loss_notes["E78"].value == 300
    assert profit_and_loss_notes["E81"].value == "=SUM(E75:E80)"
    assert profit_and_loss_notes["B83"].value == "Depreciation and amortization expense"
    assert profit_and_loss_notes["E84"].value == 1000
    assert profit_and_loss_notes["E86"].value == "=SUM(E84:E85)"
    assert profit_and_loss_notes["B88"].value == "Other Expenses"
    assert profit_and_loss_notes["E99"].value == 100
    assert profit_and_loss_notes["E114"].value == "=SUM(E90:E113)"

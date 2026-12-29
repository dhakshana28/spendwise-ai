"""Improved, leak-free ML transaction categoriser training & model benchmark.

IMPORTANT:
The labelled corpus below consists of diverse Indian banking narration templates
strictly for ML model training and evaluation. It is NEVER inserted into any
user's financial account or displayed as real user transactions.

Evaluation rigor:
- Deduplicates normalized descriptions before splitting to avoid train/test leakage.
- Compares 4 classifiers on identical 5-fold StratifiedKFold CV and 25% stratified holdout.
- Saves the highest mean 5-fold CV weighted-F1 pipeline + full honest metrics JSON.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ml_engine.categorizer import preprocess_text  # noqa: E402

TRAINING_SAMPLES: list[tuple[str, str]] = [
    # --- Salary (36) ---
    ("NEFT CR SALARY FOR MARCH TCS LTD", "Salary"),
    ("INFOSYS PAYROLL CREDIT MONTHLY SALARY", "Salary"),
    ("ACH CREDIT SALARY APRIL 2026", "Salary"),
    ("EMPLOYER SALARY CREDITED ACCOUNT", "Salary"),
    ("MONTHLY PAYSLIP CREDIT WIPRO TECHNOLOGIES", "Salary"),
    ("SAL CR ACCENTURE SOLUTIONS PVT LTD", "Salary"),
    ("SALARY CREDIT OCT PVT LTD", "Salary"),
    ("DIRECT DEPOSIT PAYROLL TECH MAHINDRA", "Salary"),
    ("MONTHLY STIPEND SALARY CREDIT", "Salary"),
    ("COMPANY PAYROLL NEFT CREDIT", "Salary"),
    ("IMPS CR COGNIZANT PAYROLL RELEASE", "Salary"),
    ("NEFT HCL TECHNOLOGIES MONTHLY SAL", "Salary"),
    ("PAYROLL TRANSFER CAPGEMINI INDIA", "Salary"),
    ("SALARY FOR THE MONTH OF JUNE", "Salary"),
    ("AMAZON DEVELOPMENT CENTRE PAYROLL CR", "Salary"),
    ("GOOGLE INDIA SALARY NEFT CREDIT", "Salary"),
    ("MICROSOFT IDC MONTHLY PAY CREDIT", "Salary"),
    ("ZOMATO CORP EMPLOYEE SALARY CR", "Salary"),
    ("RELIANCE INDUSTRIES STAFF SALARY", "Salary"),
    ("HDFC BANK EMPLOYEE PAYROLL CREDIT", "Salary"),
    ("SBI GOVT SALARY PENSION CREDIT", "Salary"),
    ("STATE GOVT TREASURY SALARY CR", "Salary"),
    ("INTERNSHIP STIPEND CREDIT MONTHLY", "Salary"),
    ("BONUS AND SALARY PAYOUT NEFT", "Salary"),
    ("ARREARS SALARY CREDIT EMPLOYER", "Salary"),
    ("NET PAY CREDIT MONTHLY WAGES", "Salary"),
    ("L&T INFOTECH SALARY DISBURSEMENT", "Salary"),
    ("IBM INDIA PAYROLL ACH CR", "Salary"),
    ("DELOITTE USI SALARY TRANSFER", "Salary"),
    ("EY GDS MONTHLY SALARY CREDIT", "Salary"),
    ("KPMG INDIA PAYROLL SETTLEMENT", "Salary"),
    ("PWC STAFF SALARY NEFT CR", "Salary"),
    ("FLIPKART INTERNET SALARY PAYROLL", "Salary"),
    ("SWIGGY CORPORATE SALARY CREDIT", "Salary"),
    ("ORACLE INDIA PAYROLL DEPOSIT", "Salary"),
    ("ADOBE SYSTEMS MONTHLY SALARY", "Salary"),
    # --- Business (32) ---
    ("IMPS CR CLIENT PAYMENT INVOICE 204", "Business"),
    ("MERCHANT SETTLEMENT RAZORPAY BUSINESS", "Business"),
    ("NEFT CR CUSTOMER INVOICE PAYMENT", "Business"),
    ("UPI CR STORE SALES SETTLEMENT", "Business"),
    ("BUSINESS RECEIPT PAYTM MERCHANT", "Business"),
    ("GST INVOICE PAYMENT RECEIVED", "Business"),
    ("VENDOR SETTLEMENT CREDIT", "Business"),
    ("SHOP DAILY COLLECTION DEPOSIT", "Business"),
    ("DISTRIBUTOR PAYMENT RECEIVED", "Business"),
    ("SALES REVENUE CREDIT ACCOUNT", "Business"),
    ("PHONEPE MERCHANT DAILY SETTLEMENT", "Business"),
    ("BHARATPE QR COLLECTION CREDIT", "Business"),
    ("STRIPE INDIA PAYOUT BUSINESS", "Business"),
    ("POS CARD SETTLEMENT BATCH CREDIT", "Business"),
    ("WHOLESALE BUYER NEFT INVOICE 89", "Business"),
    ("RETAIL COUNTER CASH DEPOSIT", "Business"),
    ("RTGS CR TRADE RECEIVABLE", "Business"),
    ("ORDER ADVANCE FROM CUSTOMER", "Business"),
    ("B2B SUPPLY CHAIN SETTLEMENT", "Business"),
    ("AMAZON SELLER FLEX PAYOUT CR", "Business"),
    ("FLIPKART SELLER SETTLEMENT CREDIT", "Business"),
    ("MEESHO SUPPLIER PAYOUT NEFT", "Business"),
    ("SWIGGY PARTNER RESTAURANT SETTLEMENT", "Business"),
    ("ZOMATO MERCHANT PAYOUT CREDIT", "Business"),
    ("CASHFREE PAYMENTS SETTLEMENT", "Business"),
    ("PAYU MERCHANT SETTLEMENT CR", "Business"),
    ("CLIENT RETAINER INVOICE 1044", "Business"),
    ("DEALER COMMISSION CREDIT NEFT", "Business"),
    ("EXPORT PROCEEDS FIRC CREDIT", "Business"),
    ("AGENCY PROJECT MILESTONE PAYMENT", "Business"),
    ("PROPRIETORSHIP CURRENT ACC RECEIPT", "Business"),
    ("BILLING RECEIPT FROM CORPORATE BUYER", "Business"),
    # --- Freelancing (30) ---
    ("UPWORK ESCROW PAYMENT FREELANCE", "Freelancing"),
    ("FIVERR PAYOUT CREDIT", "Freelancing"),
    ("CONSULTING FEE NEFT CREDIT", "Freelancing"),
    ("FREELANCE DESIGN PROJECT PAYMENT", "Freelancing"),
    ("WISE TRANSFER FREELANCE CLIENT", "Freelancing"),
    ("CONTRACT SOFTWARE DEV FEE", "Freelancing"),
    ("PAYPAL FREELANCE SETTLEMENT", "Freelancing"),
    ("ADVISORY RETAINER FEE CREDIT", "Freelancing"),
    ("TOPTAL CONTRACTOR PAYOUT", "Freelancing"),
    ("PAYONEER FREELANCE EARNINGS", "Freelancing"),
    ("INDEPENDENT CONSULTANT INVOICE", "Freelancing"),
    ("UI UX GIG PAYMENT RECEIVED", "Freelancing"),
    ("CONTENT WRITING FREELANCE FEE", "Freelancing"),
    ("VIDEO EDITING GIG UPI CR", "Freelancing"),
    ("PHOTOGRAPHY SHOOT BALANCE FEE", "Freelancing"),
    ("TUITION PRIVATE COACHING FEE CR", "Freelancing"),
    ("WORKSHOP SPEAKER HONORARIUM", "Freelancing"),
    ("GUEST LECTURE FEE CREDIT", "Freelancing"),
    ("DIGITAL MARKETING RETAINER GIG", "Freelancing"),
    ("REMOTE CONTRACTOR USD TO INR", "Freelancing"),
    ("FREELANCER.COM MILESTONE RELEASE", "Freelancing"),
    ("LOGO DESIGN COMMISSION UPI", "Freelancing"),
    ("SEO AUDIT FREELANCE PAYMENT", "Freelancing"),
    ("APP DEVELOPMENT SIDE PROJECT FEE", "Freelancing"),
    ("TECHNICAL REVIEW CONSULTANCY", "Freelancing"),
    ("DATA ANALYTICS GIG SETTLEMENT", "Freelancing"),
    ("TRANSLATION SERVICE FEE RECEIVED", "Freelancing"),
    ("SOCIAL MEDIA MANAGEMENT GIG", "Freelancing"),
    ("ARCHITECTURE DRAFTING FREELANCE", "Freelancing"),
    ("TAX FILING CONSULTATION FEE CR", "Freelancing"),
    # --- Rental income (26) ---
    ("UPI CR RENT RECEIVED FLAT 302", "Rental income"),
    ("TENANT MONTHLY HOUSE RENT CREDIT", "Rental income"),
    ("RENTAL INCOME SHOP 4 NEFT", "Rental income"),
    ("LEASE RENT PAYMENT RECEIVED", "Rental income"),
    ("APARTMENT TENANT DEPOSIT RENT", "Rental income"),
    ("PG RENT CREDIT FROM TENANT", "Rental income"),
    ("COMMERCIAL SPACE RENT RECEIPT", "Rental income"),
    ("OFFICE LEASE MONTHLY CREDIT", "Rental income"),
    ("GODOWN RENTAL PAYMENT NEFT", "Rental income"),
    ("PARKING SLOT RENT RECEIVED", "Rental income"),
    ("AIRBNB HOST PAYOUT RENTAL", "Rental income"),
    ("NOBROKER RENT CREDIT LANDLORD", "Rental income"),
    ("FLAT 10B MONTHLY RENT IMPS", "Rental income"),
    ("TENANT SURESH RENT PAYMENT", "Rental income"),
    ("RENTAL CHEQUE DEPOSIT HOUSE", "Rental income"),
    ("2BHK APARTMENT RENT RECEIVED", "Rental income"),
    ("1BHK TENANT RENT TRANSFER", "Rental income"),
    ("SHOP LEASE QUARTERLY RENT CR", "Rental income"),
    ("WAREHOUSE RENTAL INCOME CREDIT", "Rental income"),
    ("RESIDENTIAL PROPERTY RENT NEFT", "Rental income"),
    ("TENANT MAINTENANCE AND RENT CR", "Rental income"),
    ("VILLA RENT RECEIVED MONTHLY", "Rental income"),
    ("ROOM RENTAL INCOME UPI CR", "Rental income"),
    ("LAND LEASE ANNUAL RENT CREDIT", "Rental income"),
    ("CO WORKING DESK RENT RECEIPT", "Rental income"),
    ("FURNISHED FLAT RENT RECEIVED", "Rental income"),
    # --- Interest income (28) ---
    ("SB INTEREST CREDITED QUARTERLY", "Interest income"),
    ("FD INTEREST PAYOUT HDFC BANK", "Interest income"),
    ("INT.PD SAVINGS ACCOUNT CREDIT", "Interest income"),
    ("DIVIDEND CREDIT MUTUAL FUND", "Interest income"),
    ("INTEREST ON TERM DEPOSIT", "Interest income"),
    ("BONDS COUPON INTEREST CREDITED", "Interest income"),
    ("SBI SAVINGS INTEREST CREDIT", "Interest income"),
    ("ICICI FD INT PAYOUT MONTHLY", "Interest income"),
    ("AXIS BANK DEPOSIT INTEREST CR", "Interest income"),
    ("RD MATURITY INTEREST CREDITED", "Interest income"),
    ("PPF ANNUAL INTEREST CREDITED", "Interest income"),
    ("EPF INTEREST CREDIT PASSBOOK", "Interest income"),
    ("SOVEREIGN GOLD BOND INTEREST", "Interest income"),
    ("RBI FLOATING RATE BOND INT", "Interest income"),
    ("TREASURY BILL DISCOUNT GAIN", "Interest income"),
    ("STOCK DIVIDEND PAYOUT INFOSYS", "Interest income"),
    ("HDFC LTD EQUITY DIVIDEND CR", "Interest income"),
    ("TCS FINAL DIVIDEND CREDIT", "Interest income"),
    ("ITC INTERIM DIVIDEND NEFT", "Interest income"),
    ("REIT DISTRIBUTION INCOME CR", "Interest income"),
    ("INVIT INTEREST PAYOUT CREDIT", "Interest income"),
    ("NCD DEBENTURE INTEREST PAID", "Interest income"),
    ("POST OFFICE MIS INTEREST CR", "Interest income"),
    ("SCSS QUARTERLY INTEREST CREDIT", "Interest income"),
    ("FIXED DEPOSIT RENEWAL INTEREST", "Interest income"),
    ("ACCRUED INTEREST CREDITED SB", "Interest income"),
    ("KVP INTEREST PAYOUT CREDIT", "Interest income"),
    ("CORPORATE FD INTEREST DEPOSIT", "Interest income"),
    # --- Food (42) ---
    ("UPI SWIGGY ORDER BANGALORE", "Food"),
    ("ZOMATO ONLINE FOOD DELIVERY", "Food"),
    ("BLINKIT GROCERY INSTANT DELIVERY", "Food"),
    ("ZEPTO VEGETABLES AND MILK", "Food"),
    ("BIGBASKET MONTHLY GROCERIES", "Food"),
    ("POS DOMINOS PIZZA DINNER", "Food"),
    ("STARBUCKS COFFEE INDIA", "Food"),
    ("LOCAL SUPERMARKET GROCERY STORE", "Food"),
    ("RESTAURANT BILL PAYMENT UPI", "Food"),
    ("CAFE COFFEE DAY SNACKS", "Food"),
    ("KFC FOOD ORDER ONLINE", "Food"),
    ("UDUPI HOTEL BREAKFAST", "Food"),
    ("MCDONALDS BURGER ORDER POS", "Food"),
    ("PIZZA HUT ONLINE DELIVERY", "Food"),
    ("BURGER KING FOOD COURT", "Food"),
    ("SUBWAY SANDWICH LUNCH", "Food"),
    ("HALDIRAMS SWEETS AND SNACKS", "Food"),
    ("SARAVANA BHAVAN TIFFIN DINNER", "Food"),
    ("BARBEQUE NATION BUFFET BILL", "Food"),
    ("SWIGGY INSTAMART GROCERIES", "Food"),
    ("DUNZO DAILY MILK VEGETABLES", "Food"),
    ("JIOMART GROCERY ORDER ONLINE", "Food"),
    ("AMAZON FRESH VEGETABLES", "Food"),
    ("MORE SUPERMARKET PROVISION", "Food"),
    ("SPAR HYPERMARKET GROCERY", "Food"),
    ("RELIANCE SMART BAZAAR FOOD", "Food"),
    ("LULU HYPERMARKET GROCERIES", "Food"),
    ("COUNTRY DELIGHT MILK DELIVERY", "Food"),
    ("MILKBASKET MORNING GROCERY", "Food"),
    ("LICIOUS MEAT AND FISH ORDER", "Food"),
    ("FRESHTEAM BAKERY PASTRY", "Food"),
    ("CHAI POINT TEA SNACKS UPI", "Food"),
    ("THIRD WAVE COFFEE ROASTERS", "Food"),
    ("NATURAL ICE CREAM DESSERT", "Food"),
    ("BASKIN ROBBINS ICE CREAM", "Food"),
    ("BEHROUZ BIRYANI ONLINE ORDER", "Food"),
    ("FAASOS WRAP DINNER ORDER", "Food"),
    ("A2B ADYAR ANANDA BHAVAN", "Food"),
    ("SOUTH INDIAN CANTEEN MEAL", "Food"),
    ("FRESH FRUITS AND VEGGIE MANDI", "Food"),
    ("KIRANA STORE MONTHLY RATION", "Food"),
    ("OFFICE CAFETERIA LUNCH UPI", "Food"),
    # --- Shopping (38) ---
    ("AMAZON PAY INDIA SHOPPING", "Shopping"),
    ("FLIPKART ONLINE ORDER ELECTRONICS", "Shopping"),
    ("MYNTRA FASHION APPAREL", "Shopping"),
    ("AJIO CLOTHING PURCHASE", "Shopping"),
    ("NYKAA COSMETICS ORDER", "Shopping"),
    ("DMART RETAIL STORE PURCHASE", "Shopping"),
    ("RELIANCE DIGITAL APPLIANCE", "Shopping"),
    ("DECATHLON SPORTS SHOPPING", "Shopping"),
    ("CROMA ELECTRONICS MALL", "Shopping"),
    ("IKEA HOME FURNITURE", "Shopping"),
    ("MEESHO FASHION ONLINE ORDER", "Shopping"),
    ("TATA CLIQ SHOPPING MALL", "Shopping"),
    ("WESTSIDE CLOTHING RETAIL", "Shopping"),
    ("ZUDIO APPAREL STORE POS", "Shopping"),
    ("H&M FASHION STORE PURCHASE", "Shopping"),
    ("ZARA CLOTHING MALL BILL", "Shopping"),
    ("UNIQLO APPAREL RETAIL POS", "Shopping"),
    ("PANTALOONS FASHION SHOPPING", "Shopping"),
    ("SHOPPERS STOP RETAIL BILL", "Shopping"),
    ("LIFESTYLE STORES CLOTHING", "Shopping"),
    ("MAX FASHION APPAREL STORE", "Shopping"),
    ("BATA SHOE STORE FOOTWEAR", "Shopping"),
    ("NIKE RETAIL SHOES PURCHASE", "Shopping"),
    ("ADIDAS SPORTSWEAR STORE", "Shopping"),
    ("PUMA FACTORY OUTLET SHOP", "Shopping"),
    ("LENSKART EYEGLASSES ORDER", "Shopping"),
    ("TITAN EYEPLUS WATCH SHOP", "Shopping"),
    ("APPLE STORE INDIA GADGET", "Shopping"),
    ("VIJAY SALES ELECTRONICS", "Shopping"),
    ("PEPPERFRY HOME DECOR ORDER", "Shopping"),
    ("URBAN LADDER FURNITURE BUY", "Shopping"),
    ("FIRSTCRY BABY PRODUCTS", "Shopping"),
    ("MINISO GIFT AND ACCESSORIES", "Shopping"),
    ("SEPHORA BEAUTY COSMETICS", "Shopping"),
    ("MAMA EARTH SKINCARE ORDER", "Shopping"),
    ("BOAT LIFESTYLE EARPHONES", "Shopping"),
    ("TANISHQ JEWELLERY SHOWROOM", "Shopping"),
    ("FABINDIA KURTA CLOTHING", "Shopping"),
    # --- Transport (38) ---
    ("UBER INDIA RIDE PAYMENT", "Transport"),
    ("OLA CABS TRIP FARE", "Transport"),
    ("RAPIDO BIKE TAXI RIDE", "Transport"),
    ("INDIAN OIL PETROL PUMP FUEL", "Transport"),
    ("HPCL DIESEL FILLING STATION", "Transport"),
    ("BPCL FUEL CARD RECHARGE", "Transport"),
    ("IRCTC TRAIN TICKET BOOKING", "Transport"),
    ("INDIGO AIRLINES FLIGHT TICKET", "Transport"),
    ("FASTAG TOLL PLAZA RECHARGE", "Transport"),
    ("METRO RAIL SMART CARD TOPUP", "Transport"),
    ("NAMMA YATRI AUTO RIDE UPI", "Transport"),
    ("BLUSMART ELECTRIC CAB RIDE", "Transport"),
    ("MERU CABS AIRPORT DROP", "Transport"),
    ("MAKEMYTRIP FLIGHT BOOKING", "Transport"),
    ("CLEARTRIP AIR TICKET", "Transport"),
    ("GOIBIBO BUS FLIGHT TRAVEL", "Transport"),
    ("REDBUS INTERCITY BUS TICKET", "Transport"),
    ("AIR INDIA DOMESTIC FLIGHT", "Transport"),
    ("VISTARA AIRLINES BOOKING", "Transport"),
    ("SPICEJET FLIGHT TICKET PAY", "Transport"),
    ("AKASA AIR FLIGHT TICKET", "Transport"),
    ("BHARAT PETROLEUM FUEL POS", "Transport"),
    ("SHELL PETROL STATION FUEL", "Transport"),
    ("NAYARA ENERGY PETROL PUMP", "Transport"),
    ("IOCL PETROL REFILL UPI", "Transport"),
    ("NHAI FASTAG WALLET LOAD", "Transport"),
    ("DMRC DELHI METRO RECHARGE", "Transport"),
    ("BMRCL BANGALORE METRO CARD", "Transport"),
    ("CMRL CHENNAI METRO TICKET", "Transport"),
    ("MUMBAI LOCAL TRAIN PASS UTS", "Transport"),
    ("BMTC BUS DAILY PASS UPI", "Transport"),
    ("KSRTC VOLVO BUS BOOKING", "Transport"),
    ("AUTO RICKSHAW FARE UPI", "Transport"),
    ("CAR PARKING FEE MALL", "Transport"),
    ("MARUTI SERVICE CENTER CAR", "Transport"),
    ("HYUNDAI VEHICLE MAINTENANCE", "Transport"),
    ("TYRE PUNCTURE BIKE REPAIR", "Transport"),
    ("PORTER MINI TRUCK SHIFTING", "Transport"),
    # --- Rent (28) ---
    ("UPI HOUSE RENT LANDLORD", "Rent"),
    ("FLAT RENT MONTHLY NOBROKER", "Rent"),
    ("APARTMENT RENT PAYMENT NEFT", "Rent"),
    ("PG HOSTEL MONTHLY RENT", "Rent"),
    ("ROOM RENT TRANSFER OWNER", "Rent"),
    ("SOCIETY MAINTENANCE AND RENT", "Rent"),
    ("RENT PAYMENT TO PROPERTY OWNER", "Rent"),
    ("HOME LEASE MONTHLY PAYMENT", "Rent"),
    ("CRED RENT PAY LANDLORD", "Rent"),
    ("MAGICBRICKS RENT TRANSFER", "Rent"),
    ("NESTAWAY MONTHLY HOUSE RENT", "Rent"),
    ("ZOLO STAYS PG RENT UPI", "Rent"),
    ("STANZA LIVING HOSTEL RENT", "Rent"),
    ("COLIVE APARTMENT RENT PAY", "Rent"),
    ("RESIDENTIAL FLAT 401 RENT", "Rent"),
    ("2BHK LEASE RENT NEFT DR", "Rent"),
    ("LANDLORD MONTHLY RENT IMPS", "Rent"),
    ("HOUSE SECURITY DEPOSIT RENT", "Rent"),
    ("MONTHLY ACCOMMODATION RENT", "Rent"),
    ("GATED SOCIETY RENT DUES", "Rent"),
    ("TOWER B FLAT RENT TRANSFER", "Rent"),
    ("OWNER ACCOUNT RENT PAID", "Rent"),
    ("OFFICE PREMISES RENT PAYMENT", "Rent"),
    ("SHOP MONTHLY RENT LANDLORD", "Rent"),
    ("PARKING BAY RENT PAYMENT", "Rent"),
    ("RENT AGREEMENT RENEWAL PAY", "Rent"),
    ("HOSTEL MESS AND ROOM RENT", "Rent"),
    ("BACHELOR FLAT SHARE RENT", "Rent"),
    # --- Electricity (34) ---
    ("BESCOM ELECTRICITY BILL PAYMENT", "Electricity"),
    ("TATA POWER MONTHLY BILL", "Electricity"),
    ("MSEB MAHADISCOM ELECTRICITY", "Electricity"),
    ("ADANI ELECTRICITY ONLINE PAY", "Electricity"),
    ("JIOFIBER BROADBAND INTERNET BILL", "Electricity"),
    ("AIRTEL POSTPAID MOBILE BILL", "Electricity"),
    ("GAS PIPELINE UTILITY BILL", "Electricity"),
    ("MUNICIPAL WATER BILL PAYMENT", "Electricity"),
    ("ELECTRICITY UTILITY RECHARGE", "Electricity"),
    ("ACT FIBERNET WIFI BILL", "Electricity"),
    ("TANGEDCO EB BILL CHENNAI", "Electricity"),
    ("BSES RAJDHANI POWER BILL", "Electricity"),
    ("BSES YAMUNA ELECTRICITY", "Electricity"),
    ("CESC KOLKATA POWER BILL", "Electricity"),
    ("TORRENT POWER ELECTRICITY", "Electricity"),
    ("UPPCL ELECTRICITY BILL PAY", "Electricity"),
    ("KSEB KERALA ELECTRICITY", "Electricity"),
    ("TSSPDCL POWER BILL HYDERABAD", "Electricity"),
    ("INDANE LPG GAS CYLINDER", "Electricity"),
    ("HP GAS CYLINDER REFILL", "Electricity"),
    ("BHARAT GAS BOOKING UPI", "Electricity"),
    ("MAHANAGAR GAS PIPELINE BILL", "Electricity"),
    ("INDRAPRASTHA GAS IGL BILL", "Electricity"),
    ("BWSSB WATER SUPPLY BILL", "Electricity"),
    ("HATHWAY BROADBAND BILL", "Electricity"),
    ("EXCITEL WIFI INTERNET PAY", "Electricity"),
    ("BSNL LANDLINE FIBER BILL", "Electricity"),
    ("JIO PREPAID MOBILE RECHARGE", "Electricity"),
    ("VI VODAFONE IDEA RECHARGE", "Electricity"),
    ("AIRTEL XSTREAM FIBER BILL", "Electricity"),
    ("TATA PLAY DTH RECHARGE", "Electricity"),
    ("DISH TV MONTHLY RECHARGE", "Electricity"),
    ("ELECTRICITY METER PREPAID", "Electricity"),
    ("EBILL POWER UTILITY BBPS", "Electricity"),
    # --- Education (30) ---
    ("SCHOOL TUITION FEE TERM 1", "Education"),
    ("COLLEGE SEMESTER EXAM FEE", "Education"),
    ("UDEMY ONLINE COURSE PURCHASE", "Education"),
    ("COURSERA CERTIFICATION FEE", "Education"),
    ("UNACADEMY SUBSCRIPTION LEARNING", "Education"),
    ("BOOKSTORE TEXTBOOKS PURCHASE", "Education"),
    ("COACHING INSTITUTE FEES", "Education"),
    ("UNIVERSITY REGISTRATION FEE", "Education"),
    ("BYJUS LEARNING APP FEE", "Education"),
    ("VEDANTU ONLINE TUITION", "Education"),
    ("PHYSICS WALLAH BATCH FEE", "Education"),
    ("ALLEN CAREER INSTITUTE FEE", "Education"),
    ("UPGRAD DEGREE COURSE EMI", "Education"),
    ("GREAT LEARNING PROGRAM FEE", "Education"),
    ("SCALER ACADEMY TUITION", "Education"),
    ("EDX ONLINE COURSE PAYMENT", "Education"),
    ("PLURALSIGHT SKILL LICENSE", "Education"),
    ("LEETCODE PREMIUM STUDY", "Education"),
    ("IELTS EXAM REGISTRATION FEE", "Education"),
    ("GRE TOEFL TEST BOOKING", "Education"),
    ("CBSE BOARD EXAM FEE PAID", "Education"),
    ("GATE EXAM APPLICATION FEE", "Education"),
    ("UPSC COACHING TEST SERIES", "Education"),
    ("KINDLE EBOOK STUDY MATERIAL", "Education"),
    ("CROSSWORD BOOKSHOP NOVELS", "Education"),
    ("STATIONERY NOTEBOOKS PEN", "Education"),
    ("SCHOOL BUS TRANSPORT FEE", "Education"),
    ("KIDS PRESCHOOL DAYCARE FEE", "Education"),
    ("HOSTEL ADMISSION COLLEGE FEE", "Education"),
    ("CERTIFICATION WORKSHOP FEE", "Education"),
    # --- Healthcare (34) ---
    ("APOLLO PHARMACY MEDICINES", "Healthcare"),
    ("PHARMEASY ONLINE MEDICINE ORDER", "Healthcare"),
    ("TATA 1MG LAB TEST DIAGNOSTICS", "Healthcare"),
    ("FORTIS HOSPITAL CONSULTATION", "Healthcare"),
    ("MAX HEALTHCARE CLINIC BILL", "Healthcare"),
    ("DENTAL CLINIC CHECKUP PAYMENT", "Healthcare"),
    ("DOCTOR APPOINTMENT PRACTO", "Healthcare"),
    ("MEDICAL DIAGNOSTIC SCAN CENTER", "Healthcare"),
    ("MANIPAL HOSPITAL BILL PAY", "Healthcare"),
    ("NARAYANA HEALTH OPD FEE", "Healthcare"),
    ("AIIMS HOSPITAL PHARMACY", "Healthcare"),
    ("MEDPLUS PHARMACY TABLETS", "Healthcare"),
    ("NETMEDS ONLINE MEDICINES", "Healthcare"),
    ("THYROCARE BLOOD TEST PACK", "Healthcare"),
    ("DR LAL PATHLABS DIAGNOSTICS", "Healthcare"),
    ("METROPOLIS LAB TEST BILL", "Healthcare"),
    ("EYE HOSPITAL OPHTHALMOLOGY", "Healthcare"),
    ("PHYSIOTHERAPY SESSION FEE", "Healthcare"),
    ("PEDIATRICIAN CLINIC VISIT", "Healthcare"),
    ("DERMATOLOGIST SKIN CLINIC", "Healthcare"),
    ("CARDIOLOGY ECG CHECKUP", "Healthcare"),
    ("MRI CT SCAN RADIOLOGY BILL", "Healthcare"),
    ("HEALTH CHECKUP FULL BODY", "Healthcare"),
    ("VACCINATION IMMUNIZATION FEE", "Healthcare"),
    ("AYURVEDIC CLINIC MEDICINES", "Healthcare"),
    ("HOMEOPATHY DOCTOR CONSULT", "Healthcare"),
    ("SURGICAL STORE MEDICAL SUPPLY", "Healthcare"),
    ("AMBULANCE EMERGENCY CHARGES", "Healthcare"),
    ("OPTICAL CONTACT LENSES RX", "Healthcare"),
    ("CULT FIT THERAPY CONSULT", "Healthcare"),
    ("MENTAL HEALTH COUNSELLING", "Healthcare"),
    ("ENT SPECIALIST HOSPITAL", "Healthcare"),
    ("ORTHOPEDIC CLINIC XRAY", "Healthcare"),
    ("WELLNESS FOREVER CHEMIST", "Healthcare"),
    # --- Entertainment (30) ---
    ("BOOKMYSHOW MOVIE TICKETS", "Entertainment"),
    ("PVR INOX CINEMA POPCORN", "Entertainment"),
    ("CONCERT EVENT PASS BOOKING", "Entertainment"),
    ("STEAM PC GAME PURCHASE", "Entertainment"),
    ("AMUSEMENT PARK ENTRY TICKET", "Entertainment"),
    ("BOWLING ALLEY WEEKEND OUTING", "Entertainment"),
    ("IPL MATCH TICKET BOOKING", "Entertainment"),
    ("THEATRE SHOW TICKETS", "Entertainment"),
    ("CINEPOLIS MOVIE BOOKING", "Entertainment"),
    ("PLAYSTATION STORE GAME BUY", "Entertainment"),
    ("XBOX DIGITAL GAME PURCHASE", "Entertainment"),
    ("GOOGLE PLAY GAMES INAPP", "Entertainment"),
    ("COMEDY CLUB STANDUP SHOW", "Entertainment"),
    ("PAYTM INSIDER EVENT TICKET", "Entertainment"),
    ("WONDERLA THEME PARK PASS", "Entertainment"),
    ("IMAGICA WATER PARK TICKET", "Entertainment"),
    ("MUSEUM ART GALLERY ENTRY", "Entertainment"),
    ("ZOO SAFARI TOUR TICKETS", "Entertainment"),
    ("PUBG UC GAMING TOPUP", "Entertainment"),
    ("BOARD GAME CAFE ENTRY", "Entertainment"),
    ("TRAMPOLINE PARK KIDS FUN", "Entertainment"),
    ("KARAOKE LOUNGE WEEKEND", "Entertainment"),
    ("ESCAPE ROOM TEAM OUTING", "Entertainment"),
    ("GO KARTING RACING TICKET", "Entertainment"),
    ("RESORT DAY OUTING BOOKING", "Entertainment"),
    ("LIVE MUSIC FESTIVAL PASS", "Entertainment"),
    ("SPORTS TURF FOOTBALL RENT", "Entertainment"),
    ("BADMINTON COURT BOOKING", "Entertainment"),
    ("PLAYO SPORTS ARENA SLOT", "Entertainment"),
    ("EXHIBITION FAIR ENTRY FEE", "Entertainment"),
    # --- Insurance (30) ---
    ("LIC LIFE INSURANCE PREMIUM", "Insurance"),
    ("HDFC ERGO HEALTH INSURANCE", "Insurance"),
    ("ICICI LOMBARD CAR INSURANCE", "Insurance"),
    ("STAR HEALTH POLICY RENEWAL", "Insurance"),
    ("TERM PLAN ANNUAL PREMIUM", "Insurance"),
    ("BIKE INSURANCE RENEWAL ONLINE", "Insurance"),
    ("MEDICLAIM POLICY INSTALLMENT", "Insurance"),
    ("INSURANCE PREMIUM AUTO DEBIT", "Insurance"),
    ("POLICYBAZAAR INSURANCE PAY", "Insurance"),
    ("ACKO CAR INSURANCE PREMIUM", "Insurance"),
    ("DIGIT GENERAL INSURANCE", "Insurance"),
    ("CARE HEALTH INSURANCE RENEW", "Insurance"),
    ("NIVA BUPA HEALTH POLICY", "Insurance"),
    ("MAX LIFE TERM INSURANCE", "Insurance"),
    ("HDFC LIFE SANCHAY PREMIUM", "Insurance"),
    ("SBI LIFE INSURANCE RENEWAL", "Insurance"),
    ("ICICI PRUDENTIAL LIFE POL", "Insurance"),
    ("BAJAJ ALLIANZ MOTOR POLICY", "Insurance"),
    ("TATA AIA LIFE TERM PLAN", "Insurance"),
    ("KOTAK LIFE INSURANCE DEBIT", "Insurance"),
    ("NEW INDIA ASSURANCE RENEW", "Insurance"),
    ("ORIENTAL INSURANCE POLICY", "Insurance"),
    ("UNITED INDIA MOTOR INS", "Insurance"),
    ("HOME CONTENT INSURANCE PAY", "Insurance"),
    ("TRAVEL INSURANCE FOREIGN TRIP", "Insurance"),
    ("PERSONAL ACCIDENT COVER", "Insurance"),
    ("FAMILY FLOATER HEALTH PREM", "Insurance"),
    ("ULIP INSURANCE ANNUAL PREM", "Insurance"),
    ("CRITICAL ILLNESS RIDER PREM", "Insurance"),
    ("DITTO INSURANCE RENEWAL", "Insurance"),
    # --- Subscriptions (32) ---
    ("NETFLIX MONTHLY SUBSCRIPTION", "Subscriptions"),
    ("SPOTIFY PREMIUM MEMBERSHIP", "Subscriptions"),
    ("AMAZON PRIME ANNUAL PLAN", "Subscriptions"),
    ("DISNEY HOTSTAR SUBSCRIPTION", "Subscriptions"),
    ("YOUTUBE PREMIUM FAMILY PLAN", "Subscriptions"),
    ("APPLE ICLOUD STORAGE MONTHLY", "Subscriptions"),
    ("GOOGLE ONE CLOUD STORAGE", "Subscriptions"),
    ("CHATGPT PLUS SUBSCRIPTION", "Subscriptions"),
    ("SONYLIV OTT ANNUAL SUB", "Subscriptions"),
    ("ZEE5 PREMIUM MEMBERSHIP", "Subscriptions"),
    ("JIOCINEMA PREMIUM PLAN", "Subscriptions"),
    ("APPLE MUSIC SUBSCRIPTION", "Subscriptions"),
    ("APPLE TV PLUS MONTHLY", "Subscriptions"),
    ("AUDIBLE AUDIOBOOK PLAN", "Subscriptions"),
    ("KINDLE UNLIMITED MONTHLY", "Subscriptions"),
    ("MICROSOFT 365 SUBSCRIPTION", "Subscriptions"),
    ("ADOBE CREATIVE CLOUD PLAN", "Subscriptions"),
    ("NOTION PLUS WORKSPACE", "Subscriptions"),
    ("CANVA PRO ANNUAL RENEWAL", "Subscriptions"),
    ("DROPBOX PLUS CLOUD PLAN", "Subscriptions"),
    ("GITHUB COPILOT SUBSCRIPTION", "Subscriptions"),
    ("FIGMA PROFESSIONAL PLAN", "Subscriptions"),
    ("ZOOM PRO MONTHLY LICENSE", "Subscriptions"),
    ("SLACK PRO WORKSPACE SUB", "Subscriptions"),
    ("LINKEDIN PREMIUM MEMBERSHIP", "Subscriptions"),
    ("SWIGGY ONE MEMBERSHIP PLAN", "Subscriptions"),
    ("ZOMATO GOLD MEMBERSHIP", "Subscriptions"),
    ("MEDIUM MONTHLY MEMBERSHIP", "Subscriptions"),
    ("THE HINDU DIGITAL SUB", "Subscriptions"),
    ("ECONOMIC TIMES PRIME SUB", "Subscriptions"),
    ("CULT FIT ELITE MEMBERSHIP", "Subscriptions"),
    ("DUOLINGO SUPER ANNUAL", "Subscriptions"),
    # --- Additional diverse Indian bank / UPI / POS / NACH narrations ---
    ("UPI/DR/4281930/PVR INOX CINEMA TICKETS", "Entertainment"),
    ("POS 4321XX9012 BOOKMYSHOW MULTIPLEX", "Entertainment"),
    ("IMAGICA THEME PARK ONLINE BOOKING", "Entertainment"),
    ("FUNZONE ARCADE GAMING CARD RECHARGE", "Entertainment"),
    ("CONCERT PASS INSIDER.IN PAYTM", "Entertainment"),
    ("PLAYSTATION STORE DIGITAL GAME BUY", "Entertainment"),
    ("STEAM GAMES WALLET TOPUP INDIA", "Entertainment"),
    ("CRICKET MATCH STADIUM TICKET BOOKING", "Entertainment"),
    ("CLUB LOUNGE NIGHT OUT BILL POS", "Entertainment"),
    ("BOWLING ALLEY WEEKEND ENTERTAINMENT", "Entertainment"),
    ("UPI/DR/892104/APOLLO CLINIC CONSULT", "Healthcare"),
    ("POS 5120XX3312 MEDPLUS PHARMACY", "Healthcare"),
    ("1MG ONLINE MEDICINE ORDER UPI", "Healthcare"),
    ("PHARMEASY DIAGNOSTIC LAB PACKAGE", "Healthcare"),
    ("NETMEDS PRESCRIPTION REFILL DR", "Healthcare"),
    ("THYROCARE FULL BODY CHECKUP", "Healthcare"),
    ("DR LAL PATHLABS BLOOD TEST", "Healthcare"),
    ("FORTIS HOSPITAL OPD BILL PAYMENT", "Healthcare"),
    ("MANIPAL HOSPITAL PHARMACY POS", "Healthcare"),
    ("DENTAL CARE CLINIC ROOT CANAL FEE", "Healthcare"),
    ("OPTICALS LENSKART EYEGLASSES ORDER", "Healthcare"),
    ("UPI/DR/554120/HOUSE RENT LANDLORD", "Rent"),
    ("IMPS DR MONTHLY FLAT RENT OWNER", "Rent"),
    ("NEFT DR HOUSE RENT 3BHK APARTMENT", "Rent"),
    ("NOBROKER PAY RENT TO OWNER UPI", "Rent"),
    ("CRED RENTPAY APARTMENT LEASE DR", "Rent"),
    ("SOCIETY MAINTENANCE AND RENT CHQ", "Rent"),
    ("HOSTEL PG ACCOMMODATION MONTHLY RENT", "Rent"),
    ("RENT TRANSFER BANGALORE FLAT", "Rent"),
    ("SECURITY DEPOSIT TOPUP LANDLORD", "Rent"),
    ("HOUSING RENT CHEQUE CLEARED", "Rent"),
    ("UPI/DR/771290/UBER AUTO RIDE TRIP", "Transport"),
    ("OLA CABS DAILY COMMUTE PAYMENT", "Transport"),
    ("RAPIDO BIKE TAXI RIDE UPI DR", "Transport"),
    ("NAMMA YATRI AUTO FARE BANGALORE", "Transport"),
    ("DELHI METRO SMART CARD RECHARGE", "Transport"),
    ("BMRCL METRO PASS TOPUP UPI", "Transport"),
    ("IRCTC TRAIN TICKET BOOKING ONLINE", "Transport"),
    ("REDBUS VOLVO INTERCITY TICKET", "Transport"),
    ("INDIGO AIRLINES FLIGHT BOOKING", "Transport"),
    ("FASTAG TOLL PLAZA RECHARGE NHAI", "Transport"),
    ("HPCL PETROL PUMP FUEL POS DR", "Transport"),
    ("INDIAN OIL DIESEL FILL STATION", "Transport"),
    ("BPCL PETROL BUNK CARD PAYMENT", "Transport"),
    ("UPI/DR/661090/SCHOOL TUITION TERM", "Education"),
    ("COLLEGE SEMESTER EXAM FEE ONLINE", "Education"),
    ("UNIVERSITY LIBRARY AND LAB FEE", "Education"),
    ("COURSERA ONLINE CERTIFICATION COURSE", "Education"),
    ("UDEMY COURSE PURCHASE CARD DR", "Education"),
    ("UNACADEMY PLUS EXAM PREP FEE", "Education"),
    ("BYJUS TUITION CLASSES INSTALLMENT", "Education"),
    ("ALLEN COACHING CENTRE FEE NEFT", "Education"),
    ("BRITISH COUNCIL IELTS EXAM FEE", "Education"),
    ("TEXTBOOKS STATIONERY BOOKSTORE POS", "Education"),
    ("NEFT CR FREELANCE UI PROJECT INV", "Freelancing"),
    ("IMPS CR CONSULTANCY BILLING SETTLE", "Freelancing"),
    ("UPI CR SIDE GIG GRAPHIC DESIGN", "Freelancing"),
    ("WIRE CR REMOTE DEV CONTRACT PAY", "Freelancing"),
    ("STRIPE EXPRESS CONTRACTOR PAYOUT", "Freelancing"),
    ("RAZORPAY LINK FREELANCE FEE CR", "Freelancing"),
    ("CLIENT ADVISORY HONORARIUM NEFT", "Freelancing"),
    ("COPYWRITING ASSIGNMENT PAYMENT CR", "Freelancing"),
    ("NEFT CR RENT FROM TENANT SHOP 2", "Rental income"),
    ("UPI CR PG ROOM TENANT MONTHLY", "Rental income"),
    ("IMPS CR COMMERCIAL LEASE DEPOSIT", "Rental income"),
    ("HOUSE PROPERTY TENANT RENT RECEIPT", "Rental income"),
    ("OFFICE UNIT LEASE RENTAL CR", "Rental income"),
    ("SHOP RENT COLLECTED NEFT CREDIT", "Rental income"),
]

# Strictly held-out unseen realistic Indian bank narrations (NEVER used in training).
UNSEEN_EVAL_SAMPLES: list[tuple[str, str]] = [
    # Salary
    ("NEFT/SBIN/20260601/HEXAWARE TECH PAYROLL", "Salary"),
    ("ACH-CR-MINDTREE MONTHLY REMUNERATION", "Salary"),
    ("SAL CREDIT BY MPASIS CORPORATION", "Salary"),
    ("EMPLOYER MONTHLY WAGES NEFT CR", "Salary"),
    # Business
    ("IMPS/P2A/CLIENT INV 9082 WHOLESALE", "Business"),
    ("PAYTM FOR BIZ DAILY QR SETTLEMENT", "Business"),
    ("RTGS CR DEALERSHIP TRADE RECEIVABLES", "Business"),
    ("AMAZON IN SELLER PAYOUT BATCH 44", "Business"),
    # Freelancing
    ("PAYONEER CONTRACT DEV MILESTONE CR", "Freelancing"),
    ("UPI/CR/WEB REDESIGN GIG FEE", "Freelancing"),
    ("WISE EUR TO INR CONSULTING RECEIPT", "Freelancing"),
    ("GHOSTWRITING ARTICLE FREELANCE PAY", "Freelancing"),
    # Rental income
    ("UPI/CR/9981/TENANT KARTIK FLAT 4A", "Rental income"),
    ("NEFT CR GROUND FLOOR SHOP LEASE", "Rental income"),
    ("HOUSEHOLD TENANCY MONTHLY RENT INFLOW", "Rental income"),
    ("AIRBNB SUPERHOST BOOKING PAYOUT CR", "Rental income"),
    # Interest income
    ("CREDITED SB INT Q4 FY25-26", "Interest income"),
    ("TERM DEPOSIT QUARTERLY INT PAYOUT", "Interest income"),
    ("SGB SEMI ANNUAL COUPON CREDIT", "Interest income"),
    ("CORPORATE BOND INTEREST CREDIT ACH", "Interest income"),
    # Food
    ("UPI/DR/88231/ZOMATO DINNER ORDER", "Food"),
    ("POS 4412XX8812 DOMINOS PIZZA OUTLET", "Food"),
    ("SWIGGY INSTAMART GROCERY CHECKOUT", "Food"),
    ("BLINKIT VEGETABLES MILK DELIVERY DR", "Food"),
    # Shopping
    ("POS 5210XX4401 MYNTRA APPAREL SALE", "Shopping"),
    ("AMAZON PAY INDIA ELECTRONICS BUY", "Shopping"),
    ("FLIPKART RETAIL ONLINE ORDER DR", "Shopping"),
    ("CROMA STORE APPLIANCE PURCHASE POS", "Shopping"),
    # Transport
    ("UPI/DR/44210/UBER AIRPORT CAB FARE", "Transport"),
    ("SHELL PETROL STATION HIGHWAY FUEL", "Transport"),
    ("IRCTC E-TICKET CONFIRMED BOOKING", "Transport"),
    ("MUMBAI METRO ONE CARD TOPUP UPI", "Transport"),
    # Rent
    ("CRED RENTPAY HOMEOWNER TRANSFER DR", "Rent"),
    ("NEFT DR LANDLORD MONTHLY RESIDENCE", "Rent"),
    ("UPI/DR/22190/PG HOSTEL ROOM RENT", "Rent"),
    ("CHQ DR APARTMENT LEASE RENT PAYMENT", "Rent"),
    # Electricity
    ("BESCOM ONLINE POWER BILL PAYMENT", "Electricity"),
    ("TATA POWER MUMBAI ELECTRICITY DR", "Electricity"),
    ("ADANI ELECTRICITY MONTHLY UTILITY", "Electricity"),
    ("MSEDCL MAHAVITARAN BILL UPI DR", "Electricity"),
    # Education
    ("NEFT DR ST XAVIERS SCHOOL FEE", "Education"),
    ("POS BITS PILANI TUITION INSTALLMENT", "Education"),
    ("EDX PROFESSIONAL CERTIFICATE FEE", "Education"),
    ("CHQ PAID ENGINEERING COLLEGE FEE", "Education"),
    # Healthcare
    ("UPI/DR/71922/MAX HOSPITAL CHECKUP", "Healthcare"),
    ("APOLLO PHARMACY TABLETS POS DR", "Healthcare"),
    ("TATA 1MG LAB DIAGNOSTICS BOOKING", "Healthcare"),
    ("DENTIST CONSULTATION CLINIC CARD", "Healthcare"),
    # Entertainment
    ("POS 4111XX8823 CINEPOLIS MOVIE PASS", "Entertainment"),
    ("BOOKMYSHOW COMEDY SHOW TICKET DR", "Entertainment"),
    ("WONDERLA AMUSEMENT PARK ENTRY FEE", "Entertainment"),
    ("XBOX STORE GAME DOWNLOAD CHARGE", "Entertainment"),
    # Insurance
    ("NACH DR LIC TERM POLICY PREMIUM", "Insurance"),
    ("HDFC ERGO HEALTH INSURANCE RENEWAL", "Insurance"),
    ("ICICI LOMBARD CAR INSURANCE DR", "Insurance"),
    ("STAR HEALTH MEDICLAIM PREMIUM AUTO", "Insurance"),
    # Subscriptions
    ("AUTOPAY NETFLIX INDIA MONTHLY PLAN", "Subscriptions"),
    ("SPOTIFY PREMIUM FAMILY BILLING DR", "Subscriptions"),
    ("AMAZON PRIME ANNUAL MEMBERSHIP UPI", "Subscriptions"),
    ("GOOGLE ONE CLOUD STORAGE RENEWAL", "Subscriptions"),
]


def _make_vectorizer() -> FeatureUnion:
    return FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, max_features=8000)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True, max_features=12000)),
    ])


def train_and_save() -> dict:
    # Guarantee zero overlap between training and strictly unseen eval benchmark
    unseen_texts = [preprocess_text(raw) for raw, _ in UNSEEN_EVAL_SAMPLES]
    unseen_labels = [label for _, label in UNSEEN_EVAL_SAMPLES]
    unseen_set = set(unseen_texts)

    # Deduplicate by preprocessed text to guarantee zero train/test leakage
    seen: set[str] = set()
    clean_texts: list[str] = []
    clean_labels: list[str] = []
    raw_rows: list[tuple[str, str]] = []
    for raw, label in TRAINING_SAMPLES:
        proc = preprocess_text(raw)
        if proc in seen or proc in unseen_set:
            continue
        seen.add(proc)
        clean_texts.append(proc)
        clean_labels.append(label)
        raw_rows.append((raw, label))

    x_train, x_test, y_train, y_test = train_test_split(
        clean_texts, clean_labels, test_size=0.25, random_state=42, stratify=clean_labels
    )

    candidates = {
        "LogisticRegression": Pipeline([
            ("tfidf", _make_vectorizer()),
            ("clf", LogisticRegression(max_iter=1500, C=4.0, class_weight="balanced", random_state=42)),
        ]),
        "CalibratedLinearSVC": Pipeline([
            ("tfidf", _make_vectorizer()),
            ("clf", CalibratedClassifierCV(LinearSVC(C=1.2, class_weight="balanced", random_state=42), cv=3)),
        ]),
        "ComplementNB": Pipeline([
            ("tfidf", _make_vectorizer()),
            ("clf", ComplementNB(alpha=0.35)),
        ]),
        "SGD_LogLoss": Pipeline([
            ("tfidf", _make_vectorizer()),
            ("clf", SGDClassifier(loss="log_loss", max_iter=1500, alpha=1e-4, class_weight="balanced", random_state=42)),
        ]),
    }

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    comparison: list[dict] = []
    best_name = ""
    best_cv = -1.0
    best_holdout_acc = 0.0
    best_holdout_f1 = 0.0
    best_unseen_acc = 0.0
    best_unseen_f1 = 0.0
    best_report = {}

    for name, pipe in candidates.items():
        cv_scores = cross_val_score(pipe, clean_texts, clean_labels, cv=skf, scoring="f1_weighted")
        pipe.fit(x_train, y_train)
        preds = pipe.predict(x_test)
        acc = float(accuracy_score(y_test, preds))
        f1 = float(f1_score(y_test, preds, average="weighted"))

        # Evaluate generalization on strictly held-out unseen narrations (fit only on clean_texts)
        pipe.fit(clean_texts, clean_labels)
        unseen_preds = pipe.predict(unseen_texts)
        u_acc = float(accuracy_score(unseen_labels, unseen_preds))
        u_f1 = float(f1_score(unseen_labels, unseen_preds, average="weighted"))

        mean_cv = float(cv_scores.mean())
        std_cv = float(cv_scores.std())
        comparison.append({
            "model": name,
            "holdout_accuracy": round(acc, 4),
            "holdout_weighted_f1": round(f1, 4),
            "unseen_accuracy": round(u_acc, 4),
            "unseen_weighted_f1": round(u_f1, 4),
            "cv_5fold_mean_f1": round(mean_cv, 4),
            "cv_5fold_std_f1": round(std_cv, 4),
        })
        if mean_cv > best_cv:
            best_cv = mean_cv
            best_name = name
            best_holdout_acc = acc
            best_holdout_f1 = f1
            best_unseen_acc = u_acc
            best_unseen_f1 = u_f1
            best_report = classification_report(y_test, preds, zero_division=0, output_dict=True)

    # Refit winning architecture on full deduplicated corpus (zero unseen overlap)
    final_pipeline = candidates[best_name]
    final_pipeline.fit(clean_texts, clean_labels)

    # Compute exact confusion matrix + precision/recall/macro-F1 on holdout split
    final_holdout = candidates[best_name]
    final_holdout.fit(x_train, y_train)
    holdout_preds = final_holdout.predict(x_test)
    classes_sorted = sorted(set(clean_labels))
    cm = confusion_matrix(y_test, holdout_preds, labels=classes_sorted).tolist()
    macro_f1 = float(f1_score(y_test, holdout_preds, average="macro", zero_division=0))
    w_prec = float(precision_score(y_test, holdout_preds, average="weighted", zero_division=0))
    w_rec = float(recall_score(y_test, holdout_preds, average="weighted", zero_division=0))

    # Refit winning pipeline on full deduplicated training corpus
    final_pipeline.fit(clean_texts, clean_labels)

    metrics = {
        "model_type": f"FeatureUnion(word+char TF-IDF) + {best_name}",
        "selected_classifier": best_name,
        "training_corpus_size": len(clean_texts),
        "deduplicated_from": len(TRAINING_SAMPLES),
        "unseen_benchmark_size": len(unseen_texts),
        "classes": classes_sorted,
        "holdout_accuracy": round(best_holdout_acc, 4),
        "holdout_weighted_f1": round(best_holdout_f1, 4),
        "holdout_macro_f1": round(macro_f1, 4),
        "holdout_weighted_precision": round(w_prec, 4),
        "holdout_weighted_recall": round(w_rec, 4),
        "confusion_matrix": {"labels": classes_sorted, "matrix": cm},
        "unseen_accuracy": round(best_unseen_acc, 4),
        "unseen_weighted_f1": round(best_unseen_f1, 4),
        "cv_5fold_mean_f1": round(best_cv, 4),
        "cv_5fold_std_f1": round(
            next(c["cv_5fold_std_f1"] for c in comparison if c["model"] == best_name), 4
        ),
        "model_comparison": sorted(comparison, key=lambda c: c["cv_5fold_mean_f1"], reverse=True),
        "confidence_policy": {
            "auto_confident_threshold": 0.55,
            "review_threshold": 0.35,
            "note": "Predictions below 0.35 fall back to regex rules or flag manual review.",
        },
        "corpus_note": (
            "Trained on deduplicated Indian banking narration templates strictly for ML categoriser "
            "training & evaluation; NOT real user financial data. Real-world accuracy depends on unseen merchant strings."
        ),
        "classification_report": best_report,
    }

    out_dir = ROOT / "trained_models"
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": final_pipeline, "metrics": metrics}, out_dir / "categorizer.joblib")
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    # Controlled synthetic evaluation benchmarks for Forecasting & Isolation Forest
    # (Strictly labelled synthetic benchmarks — NEVER inserted into any user account.)
    benchmarks = run_controlled_ml_benchmarks()
    (out_dir / "ml_benchmarks.json").write_text(json.dumps(benchmarks, indent=2), encoding="utf-8")

    ds_dir = ROOT / "datasets"
    ds_dir.mkdir(parents=True, exist_ok=True)
    with (ds_dir / "transaction_categorizer_corpus.csv").open("w", encoding="utf-8") as fh:
        fh.write("description,category\n")
        for desc, cat in raw_rows:
            safe = desc.replace('"', '""')
            fh.write(f'"{safe}","{cat}"\n')

    return metrics


def run_controlled_ml_benchmarks() -> dict:
    """Reproducible controlled evaluation for Expense Forecasting & Isolation Forest."""
    import math
    from datetime import date

    from app.ml_engine.analytics_and_forecast import detect_anomalies, forecast_expenses
    from app.utils.dates import add_months

    base_d = date(2025, 1, 15)
    patterns: dict[str, list[float]] = {
        "steady_salaried": [
            34500, 35200, 34900, 35600, 35100, 34800,
            35400, 35900, 34700, 35300, 35500, 35000,
            35200, 34800, 35700, 35100, 35400, 35000,
        ],
        "trending_growth": [
            30000 + i * 950 + (450 if i % 3 == 0 else -300) for i in range(18)
        ],
        "seasonal_festive": [
            36000 + (9500 if (i % 12) in (9, 10) else 0) + round(2200 * math.sin(2 * math.pi * i / 12))
            for i in range(18)
        ],
    }

    forecast_results: list[dict] = []
    for name, vals in patterns.items():
        txns = [
            {
                "id": f"bench_{name}_{i}",
                "transaction_type": "expense",
                "transaction_date": add_months(base_d, i).isoformat(),
                "amount_paise": int(round(v * 100)),
                "category": "Food",
                "is_essential": True,
            }
            for i, v in enumerate(vals)
        ]
        fc = forecast_expenses(txns, horizon_months=3, profile_monthly_income=80000)
        forecast_results.append({
            "pattern": name,
            "months": len(vals),
            "selected_model": fc["selected_model"],
            "model_comparison": fc["model_comparison"],
        })

    # Controlled Isolation Forest benchmark (27 normal + 3 injected high-spend outliers)
    synth_txns: list[dict] = []
    for i in range(27):
        cat = ["Food", "Transport", "Shopping"][i % 3]
        amt = 450 + (i % 5) * 180 if cat == "Food" else (300 + (i % 4) * 120 if cat == "Transport" else 1500 + (i % 4) * 350)
        synth_txns.append({
            "id": f"norm_{i}",
            "description": f"Regular {cat} spend {i}",
            "category": cat,
            "transaction_date": f"2026-06-{(i % 28) + 1:02d}",
            "amount_paise": int(amt * 100),
        })
    injected_ids = {"out_food", "out_transport", "out_shopping"}
    synth_txns.extend([
        {"id": "out_food", "description": "Banquet Catering Outlier", "category": "Food", "transaction_date": "2026-06-14", "amount_paise": 18500 * 100},
        {"id": "out_transport", "description": "Emergency Flight Outlier", "category": "Transport", "transaction_date": "2026-06-21", "amount_paise": 22000 * 100},
        {"id": "out_shopping", "description": "Electronics Spike Outlier", "category": "Shopping", "transaction_date": "2026-06-28", "amount_paise": 48000 * 100},
    ])
    anom = detect_anomalies(synth_txns)
    flagged_ids = {item["transaction_id"] for item in anom["items"]}
    tp = len(flagged_ids & injected_ids)
    fp = len(flagged_ids - injected_ids)
    fn = len(injected_ids - flagged_ids)

    return {
        "benchmark_note": (
            "Controlled synthetic evaluation benchmarks ONLY (reproducible script output). "
            "Never inserted into user accounts and not claimed as real-world fraud accuracy."
        ),
        "expense_forecasting_benchmarks": forecast_results,
        "isolation_forest_benchmark": {
            "method": anom["method"],
            "total_transactions": len(synth_txns),
            "injected_outliers": len(injected_ids),
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "recall": round(tp / len(injected_ids), 4),
            "precision": round(tp / max(tp + fp, 1), 4),
        },
    }


if __name__ == "__main__":
    result = train_and_save()
    print(json.dumps({k: v for k, v in result.items() if k != "classification_report"}, indent=2))

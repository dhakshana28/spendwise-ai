import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../providers/app_providers.dart';
import 'financial_glossary_ta.dart';

/// Reviewed, offline financial education entry with all 6 beginner-friendly sections.
class GlossaryTerm {
  const GlossaryTerm({
    required this.key,
    required this.title,
    required this.simpleLabel,
    required this.whatItMeans,
    required this.howItWorks,
    required this.example,
    required this.benefits,
    required this.risks,
    required this.whenUseful,
    this.source,
  });

  final String key;
  final String title;
  final String simpleLabel;
  final String whatItMeans;
  final String howItWorks;
  final String example;
  final String benefits;
  final String risks;
  final String whenUseful;
  final String? source;
}

/// Complete offline financial glossary (19 core Indian personal-finance topics).
/// All illustrative examples are strictly labelled as examples — never personal results.
class FinancialGlossary {
  FinancialGlossary._();

  static const List<GlossaryTerm> allTerms = [
    GlossaryTerm(
      key: 'income_expenses',
      title: 'Income & Expenses',
      simpleLabel: 'Money coming in vs money going out',
      whatItMeans:
          'Income is money you receive (like salary or business earnings). Expenses are money you spend on living, bills, or shopping.',
      howItWorks:
          'Subtract your monthly expenses from your monthly income. Whatever stays positive is your monthly savings.',
      example:
          'Illustrative example: If you earn ₹50,000 and spend ₹35,000 in a month, ₹15,000 remains available to save or pay goals.',
      benefits: 'Helps you see clearly where your money goes each month.',
      risks: 'Spending more than you earn leads to borrowing and stress.',
      whenUseful:
          'Track this every month before planning any loan or investment.',
    ),
    GlossaryTerm(
      key: 'budgeting',
      title: 'Budgeting',
      simpleLabel: 'Giving every rupee a clear job',
      whatItMeans:
          'A budget is a simple monthly plan separating essential needs (rent, food, bills), optional wants (eating out, travel), and savings.',
      howItWorks:
          'Set realistic spending limits based on past actual transactions and review progress weekly.',
      example:
          'Illustrative example: On ₹40,000 income, allocating ₹22,000 to needs, ₹8,000 to wants, and ₹10,000 to savings keeps cash flow predictable.',
      benefits: 'Prevents surprise shortfalls near the end of the month.',
      risks:
          'Overly strict budgets can feel hard to follow if you leave no buffer for occasional expenses.',
      whenUseful:
          'Useful whenever starting a job, repaying debt, or saving for a big purchase.',
    ),
    GlossaryTerm(
      key: 'bank_cash',
      title: 'Bank Balances & Cash in Hand',
      simpleLabel: 'Money available to use',
      whatItMeans:
          'Your bank balances plus physical cash in your wallet represent money you can access right away.',
      howItWorks:
          'Moving money from your bank to cash (an ATM withdrawal) changes where the money sits, NOT your total wealth.',
      example:
          'Illustrative example: Withdrawing ₹5,000 from SBI reduces SBI by ₹5,000 and adds ₹5,000 to Cash Wallet. Total money stays identical.',
      benefits:
          'Prevents accidentally counting ATM withdrawals as extra expenses.',
      risks:
          'Keeping very large sums in physical cash earns no interest and carries theft/loss risk.',
      whenUseful:
          'Useful for daily spending and tracking transfers accurately.',
    ),
    GlossaryTerm(
      key: 'emergency_fund',
      title: 'Emergency Fund',
      simpleLabel: 'Protected safety money',
      whatItMeans:
          'Money set aside strictly for unexpected events like job loss, medical bills, or urgent repairs.',
      howItWorks:
          'Multiply your essential monthly expenses and loan payments by the number of safety months you want (typically 6 months).',
      example:
          'Illustrative example: If essentials + loan payments are ₹30,000/month, a 6-month safety fund target is ₹1,80,000.',
      benefits:
          'Lets you handle emergencies without selling investments at a loss or taking high-interest debt.',
      risks:
          'Putting emergency money into risky equity funds can leave you short during market drops.',
      whenUseful:
          'Build this before committing savings to non-essential purchases.',
    ),
    GlossaryTerm(
      key: 'assets_liabilities',
      title: 'Assets & Liabilities',
      simpleLabel: 'What you own vs what you owe',
      whatItMeans:
          'Assets are things of value you own (cash, bank money, FDs, gold, property). Liabilities are debts you owe (loans, credit card bills).',
      howItWorks:
          'List each asset once at current value and each loan at remaining unpaid principal.',
      example:
          'Illustrative example: Bank ₹2L + FD ₹1L = ₹3L assets. Car loan remaining ₹1.5L = ₹1.5L liabilities.',
      benefits: 'Gives an honest snapshot of your overall financial strength.',
      risks:
          'Mixing locked-in assets with usable cash can make you overestimate what you can spend today.',
      whenUseful: 'Review quarterly or before taking a new loan.',
    ),
    GlossaryTerm(
      key: 'net_worth',
      title: 'Net Worth',
      simpleLabel: 'Total assets minus total debts',
      whatItMeans:
          'The true value left over if you used everything you own to pay off everything you owe.',
      howItWorks: 'Net Worth = Total Assets − Total Outstanding Liabilities.',
      example:
          'Illustrative example: ₹12,00,000 in assets minus ₹4,00,000 in loans equals ₹8,00,000 net worth.',
      benefits: 'Best single indicator of long-term wealth progress.',
      risks:
          'Can look strong even with low usable cash if most value is tied up in property.',
      whenUseful: 'Use it to compare long-term financial plans fairly.',
    ),
    GlossaryTerm(
      key: 'loan_principal_interest',
      title: 'Loan Principal & Interest',
      simpleLabel: 'Amount borrowed vs cost of borrowing',
      whatItMeans:
          'Principal is the actual amount you borrow. Interest is the extra fee the lender charges for lending that money.',
      howItWorks:
          'Early monthly payments go mostly toward interest; later payments reduce principal faster.',
      example:
          'Illustrative example: Borrowing ₹5,00,000 at 9% for 5 years costs ~₹1,22,750 in total interest.',
      benefits:
          'Understanding the split shows why early prepayments save large interest amounts.',
      risks:
          'Longer repayment periods reduce monthly payments but sharply increase total interest paid.',
      whenUseful:
          'Always compare total interest alongside monthly payment before borrowing.',
      source: 'RBI Key Facts Statement (KFS): https://www.rbi.org.in/',
    ),
    GlossaryTerm(
      key: 'emi',
      title: 'EMI (Monthly Loan Payment)',
      simpleLabel: 'Fixed monthly loan instalment',
      whatItMeans:
          'Equated Monthly Instalment — the monthly amount you pay to repay both loan principal and interest.',
      howItWorks:
          'Calculated from loan amount, interest rate, and repayment period (tenure). On floating-rate loans, EMI or tenure may change if interest rates move.',
      example:
          'Illustrative example: A ₹7,00,000 loan at 9.2% for 60 months has a monthly payment of about ₹14,599.',
      benefits: 'Predictable monthly budgeting for fixed-rate loans.',
      risks: 'Missing an EMI attracts penalties and hurts credit history.',
      whenUseful:
          'Keep total EMIs comfortably below what your monthly surplus can sustain.',
      source: 'RBI Master Directions: https://www.rbi.org.in/',
    ),
    GlossaryTerm(
      key: 'apr',
      title: 'APR (Actual Yearly Borrowing Cost)',
      simpleLabel: 'True yearly loan cost including fees',
      whatItMeans:
          'Annual Percentage Rate — combines the stated interest rate with processing fees, documentation charges, and mandatory upfront costs.',
      howItWorks:
          'Calculated from the actual cash you receive after fees and the full schedule of payments you make.',
      example:
          'Illustrative example: A "12% flat rate" personal loan over 3 years actually costs ~21.2% APR in true reducing-balance terms.',
      benefits:
          'Lets you compare two loan offers fairly even when one hides charges in fees.',
      risks:
          'Comparing only headline interest rates can make an expensive loan look cheap.',
      whenUseful:
          'Mandatory disclosure in lender Key Facts Statements in India.',
      source:
          'RBI KFS Circular (2024): https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12663&Mode=',
    ),
    GlossaryTerm(
      key: 'down_payment',
      title: 'Down Payment',
      simpleLabel: 'Amount paid upfront from your savings',
      whatItMeans:
          'The portion of a purchase price you pay today out of your own money before borrowing the rest.',
      howItWorks: 'Loan Amount = Total Purchase Cost − Down Payment.',
      example:
          'Illustrative example: For a ₹10,00,000 car, paying ₹3,00,000 upfront leaves a ₹7,00,000 loan.',
      benefits:
          'A larger down payment lowers your loan amount, monthly payment, and total interest.',
      risks: 'Paying too much upfront can drain your emergency safety buffer.',
      whenUseful:
          'Balance down payment size against keeping 6 months of emergency savings intact.',
    ),
    GlossaryTerm(
      key: 'fd',
      title: 'Fixed Deposit (FD)',
      simpleLabel: 'Agreed bank interest deposit',
      whatItMeans:
          'A lump sum deposited with a bank for a chosen period at an agreed interest rate.',
      howItWorks:
          'Interest either compounds inside the deposit (cumulative) or pays out monthly/quarterly/yearly. Breaking early usually attracts a penalty.',
      example:
          'Illustrative example: ₹1,00,000 in a 7% cumulative FD compounded quarterly grows to ~₹1,07,186 before tax in 1 year.',
      benefits: 'Predictable, low-volatility contractual returns.',
      risks:
          'Interest is taxable at your income tax slab; post-tax returns may trail inflation. TDS applies above ₹50,000/yr (₹1,00,000 senior, w.e.f. Apr 1, 2025).',
      whenUseful:
          'Suitable for short-term goals, conservative reserves, and predictable cash-flow support.',
      source: 'Income Tax Department: https://www.incometax.gov.in/',
    ),
    GlossaryTerm(
      key: 'rd',
      title: 'Recurring Deposit (RD)',
      simpleLabel: 'Save a fixed amount monthly',
      whatItMeans:
          'A bank deposit where you save a fixed sum every month for an agreed period at a fixed rate.',
      howItWorks:
          'Each monthly deposit earns interest until maturity under the bank’s compounding convention.',
      example:
          'Illustrative example: Depositing ₹5,000/month at 7% for 12 months yields ~₹62,311 before tax on ₹60,000 saved.',
      benefits: 'Builds a disciplined monthly saving habit with low risk.',
      risks:
          'Interest is taxable at your slab rate; missed instalments can attract small penalties.',
      whenUseful:
          'Useful when you have steady monthly surplus and want a near-term savings goal.',
    ),
    GlossaryTerm(
      key: 'sip',
      title: 'SIP (Regular Monthly Investment)',
      simpleLabel: 'Invest a fixed sum every month',
      whatItMeans:
          'Systematic Investment Plan — a disciplined way to invest a fixed monthly amount into a mutual fund.',
      howItWorks:
          'Buys units each month automatically; you buy more units when prices dip and fewer when prices rise.',
      example:
          'Illustrative example: ₹10,000/month for 5 years = ₹6,00,000 invested. Market value depends on actual fund performance (not guaranteed).',
      benefits:
          'Makes long-term investing easy from small monthly amounts and reduces timing stress.',
      risks:
          'Returns fluctuate with markets and can be negative, especially over short durations.',
      whenUseful:
          'Best suited for medium-to-long-term goals (5+ years) you can stay invested through ups and downs.',
      source: 'AMFI India: https://www.amfiindia.com/',
    ),
    GlossaryTerm(
      key: 'swp',
      title: 'SWP (Regular Withdrawals)',
      simpleLabel: 'Withdraw money regularly from an investment',
      whatItMeans:
          'Systematic Withdrawal Plan — takes out a fixed monthly amount from an existing investment balance.',
      howItWorks:
          'Each month returns grow/shrink the remaining balance and then your withdrawal is deducted.',
      example:
          'Illustrative example: Withdrawing ₹15,000/month from ₹1,00,000 at 0% return exhausts the balance in month 7.',
      benefits:
          'Can provide steady monthly cash flow for living costs or supporting EMIs.',
      risks:
          'Withdrawals often consume your original principal too — poor early returns can deplete the balance before your loan ends.',
      whenUseful:
          'Use only with careful depletion testing and backup reserves.',
      source: 'SEBI Investor Education: https://investor.sebi.gov.in/',
    ),
    GlossaryTerm(
      key: 'mutual_funds',
      title: 'Mutual Funds',
      simpleLabel: 'Pooled market-linked investments',
      whatItMeans:
          'A fund that pools money from many investors to buy stocks (equity funds), bonds (debt funds), or both.',
      howItWorks:
          'Professional fund managers manage the basket; unit prices (NAV) rise and fall daily based on market values.',
      example:
          'Illustrative example: An equity index fund tracks a basket of large companies rather than betting on one single stock.',
      benefits:
          'Built-in diversification and easy liquidity (except lock-in funds like ELSS).',
      risks:
          'No guaranteed returns; subject to market swings, expense ratios, exit loads, and capital gains taxes.',
      whenUseful:
          'Helpful for goals longer than 3–5 years when you accept market ups and downs.',
      source: 'SEBI Investor Education: https://investor.sebi.gov.in/',
    ),
    GlossaryTerm(
      key: 'inflation',
      title: 'Inflation',
      simpleLabel: 'Prices rising over time',
      whatItMeans:
          'The gradual rise in prices that reduces what ₹100 can buy in the future.',
      howItWorks:
          'At 6% yearly inflation, an expense of ₹50,000 today could cost ~₹66,900 in 5 years.',
      example:
          'Illustrative example: A car or college course costing ₹10L today may cost ~₹13.4L after 5 years at 6% inflation.',
      benefits:
          'Factoring inflation prevents under-saving for long-term goals.',
      risks:
          'Low-interest savings earning less than inflation quietly lose buying power.',
      whenUseful:
          'Always review inflation-adjusted net worth alongside plain rupee totals.',
    ),
    GlossaryTerm(
      key: 'taxation',
      title: 'Taxation (Estimates)',
      simpleLabel: 'Taxes that reduce real returns',
      whatItMeans:
          'Taxes applied on FD/RD interest and mutual fund gains — reducing what you actually keep.',
      howItWorks:
          'FD/RD interest and debt funds are taxed at your slab rate. Equity MF gains (>12m) have 12.5% LTCG above ₹1.25L/yr; ≤12m have 20% STCG.',
      example:
          'Illustrative example: Earning ₹2,00,000 equity LTCG in a year leaves ₹75,000 taxable (₹1.25L exempt) → ~₹9,375 base tax before cess.',
      benefits:
          'Comparing post-tax numbers prevents overestimating net profit.',
      risks:
          'TDS deducted by a bank is NOT necessarily your final tax; tax rules can change each Union Budget.',
      whenUseful: 'Always compare strategies on post-tax projected net worth.',
      source: 'Income Tax Department: https://www.incometax.gov.in/',
    ),
    GlossaryTerm(
      key: 'loan_prepayment',
      title: 'Loan Prepayment',
      simpleLabel: 'Paying extra early to save interest',
      whatItMeans:
          'Paying extra money above your regular monthly payment directly toward reducing your loan principal.',
      howItWorks:
          'Because interest is charged on remaining balance, cutting principal early saves compounding interest for the rest of the tenure.',
      example:
          'Illustrative example: Adding ₹3,000/month extra on a ₹7L 9.2% car loan reduces months and saves thousands in interest.',
      benefits:
          'Guaranteed effective return equal to the loan interest rate saved; retail floating loans have 0% penalty under RBI rules.',
      risks:
          'Fixed-rate or business loans may charge prepayment fees; never drain emergency funds to prepay a loan.',
      whenUseful:
          'Especially strong when loan interest exceeds safe post-tax deposit returns.',
      source: 'RBI Pre-payment Rules: https://www.rbi.org.in/',
    ),
    GlossaryTerm(
      key: 'diversification',
      title: 'Diversification & Financial Risk',
      simpleLabel: 'Do not put all savings in one basket',
      whatItMeans:
          'Spreading your money across safe accessible cash, fixed deposits, and growth investments rather than betting on one option.',
      howItWorks:
          'If one asset drops in value or gets locked up, other buckets protect your monthly obligations.',
      example:
          'Illustrative example: Keeping emergency funds in cash/savings, near-term needs in FD, and long-term wealth in diversified equity funds.',
      benefits:
          'Smooths ups and downs and reduces panic selling during market falls.',
      risks:
          'Diversification lowers single-asset shock risk, but cannot eliminate overall market loss risk.',
      whenUseful: 'Useful in almost every multi-year financial plan.',
    ),
    GlossaryTerm(
      key: 'step_up_sip',
      title: 'Step-up SIP',
      simpleLabel: 'Increasing your monthly SIP every year',
      whatItMeans:
          'A regular mutual fund SIP where you increase your monthly contribution every year by a fixed percentage (e.g. 10%) or fixed rupee amount (e.g. ₹1,000).',
      howItWorks:
          'As your salary grows, your monthly investment grows too — compounding larger amounts for longer.',
      example:
          'Illustrative example: Starting at ₹5,000/month and raising it 10% yearly reaches ₹5,500 in year 2, ₹6,050 in year 3, building significantly more than a flat ₹5,000 SIP.',
      benefits: 'Aligns savings with income growth and helps beat inflation.',
      risks:
          'Market returns are not guaranteed; commit only to step-ups you can afford during slow income years.',
      whenUseful:
          'Ideal for salaried or growing-income investors planning long-term goals.',
      source: 'AMFI: https://www.amfiindia.com/',
    ),
    GlossaryTerm(
      key: 'stp',
      title: 'STP (Systematic Transfer Plan)',
      simpleLabel: 'Moving money gradually between funds',
      whatItMeans:
          'Automatically shifting a fixed sum at regular intervals from one mutual fund (usually lower-risk liquid/debt) to another (usually equity).',
      howItWorks:
          'Each transfer redeems units from the source fund and invests into the destination fund. Transfers are NOT fresh income.',
      example:
          'Illustrative example: Putting ₹6,00,000 in a liquid fund and transferring ₹50,000/month into an equity index fund over 12 months spreads market entry timing.',
      benefits:
          'Reduces the risk of investing a large lump sum on a single peak market day.',
      risks:
          'Each redemption from the source fund can trigger exit loads and capital gains tax; equity returns remain non-guaranteed.',
      whenUseful:
          'Useful when deploying a bonus, inheritance, or existing lump sum gradually.',
      source: 'SEBI Investor Education: https://investor.sebi.gov.in/',
    ),
    GlossaryTerm(
      key: 'bonds',
      title: 'Bonds & Yield (YTM)',
      simpleLabel: 'Lending money for fixed coupon interest',
      whatItMeans:
          'A bond is a debt instrument where you lend money to a government or company in return for periodic interest (coupon) and principal repayment at maturity.',
      howItWorks:
          'Yield to Maturity (YTM) measures your estimated annualized return based on purchase price, coupons, and remaining time to maturity.',
      example:
          'Illustrative example: A ₹1,000 face-value bond paying 8% coupon bought at ₹980 gives ₹80/year plus ₹20 at maturity.',
      benefits:
          'Offers predictable scheduled cash flows compared with equity shares.',
      risks:
          'Credit risk (high ratings like AAA are NOT guarantees), interest-rate risk (bond prices fall when rates rise), and liquidity risk.',
      whenUseful:
          'Useful for diversifying fixed-income allocations beyond bank deposits.',
      source: 'SEBI Debt Market Education: https://investor.sebi.gov.in/',
    ),
    GlossaryTerm(
      key: 'deposit_insurance',
      title: 'DICGC Deposit Insurance',
      simpleLabel: 'Up to ₹5 lakh safety cover per bank',
      whatItMeans:
          'Deposit Insurance and Credit Guarantee Corporation (DICGC) protects eligible bank deposits up to ₹5,00,000 per depositor per insured bank (principal + eligible accrued interest combined).',
      howItWorks:
          'All accounts you hold in the same bank in the same right and same capacity are added together across all branches to check the ₹5,00,000 ceiling (effective 4 Feb 2020).',
      example:
          'Illustrative example: Holding ₹3L in SBI Savings + ₹4L in an SBI FD totals ₹7L at SBI — ₹5L is within cover and ₹2L is above the limit.',
      benefits:
          'Helps you spread large deposits across multiple insured banks for stronger protection.',
      risks:
          'Cash in hand, mutual funds, stocks, corporate bonds, and PPF are NOT covered by DICGC.',
      whenUseful:
          'Important whenever total savings and FDs in any single bank approach or exceed ₹5,00,000.',
      source: 'DICGC Official: https://www.dicgc.org.in/',
    ),
    GlossaryTerm(
      key: 'credit_card_debt',
      title: 'Credit Card Debt & Minimum Due',
      simpleLabel: 'Why paying only the minimum gets expensive',
      whatItMeans:
          'Unpaid credit card balances typically charge very high monthly interest (often 3%–3.5%/month, over 40%+ annualized).',
      howItWorks:
          'Paying only the minimum due (around 5%) avoids late fees, but leaves most principal compounding high interest every month.',
      example:
          'Illustrative example: On ₹50,000 at 3.5%/month, paying only ₹2,500 minimum stretches repayment for years and costs tens of thousands in interest.',
      benefits:
          'Paying the full bill before the due date keeps credit card usage interest-free.',
      risks:
          'Prolonged minimum-due payments can trap you in fast-growing debt and hurt credit health.',
      whenUseful:
          'Always clear credit card debt before chasing uncertain investment returns.',
    ),
    GlossaryTerm(
      key: 'retirement_corpus',
      title: 'Retirement Corpus',
      simpleLabel: 'Total savings needed to stop working comfortably',
      whatItMeans:
          'The lump sum required at retirement so that regular withdrawals (adjusted for rising prices) cover living expenses until life expectancy.',
      howItWorks:
          'First estimate future monthly expenses using inflation, subtract expected pension income, then calculate the corpus needed to fund the remaining retirement years.',
      example:
          'Illustrative example: ₹40,000/month today at 6% inflation becomes ~₹1,28,000/month in 20 years.',
      benefits:
          'Starting early reduces the monthly investment needed thanks to compounding.',
      risks:
          'Underestimating inflation, living longer than planned, or poor post-retirement returns can deplete savings early.',
      whenUseful:
          'Review yearly and adjust contributions as income and expenses change.',
    ),
  ];

  static GlossaryTerm forLanguage(GlossaryTerm term, String langCode) {
    if (langCode == 'ta') {
      return financialGlossaryTa[term.key] ?? term;
    }
    return term;
  }

  static GlossaryTerm? byKey(String key, {String langCode = 'en'}) {
    for (final t in allTerms) {
      if (t.key == key) return forLanguage(t, langCode);
    }
    return null;
  }

  static List<GlossaryTerm> search(String query) {
    final q = query.trim().toLowerCase();
    if (q.isEmpty) return allTerms;
    return allTerms
        .where(
          (t) =>
              t.title.toLowerCase().contains(q) ||
              t.simpleLabel.toLowerCase().contains(q) ||
              t.whatItMeans.toLowerCase().contains(q),
        )
        .toList();
  }
}

/// Reusable inline help icon that opens a clean, offline beginner explanation sheet.
class FinancialInfoButton extends StatelessWidget {
  const FinancialInfoButton({super.key, required this.termKey, this.size = 18});

  final String termKey;
  final double size;

  @override
  Widget build(BuildContext context) {
    final lang = _safeLang(context);
    final term = FinancialGlossary.byKey(termKey, langCode: lang);
    if (term == null) return const SizedBox.shrink();
    return IconButton(
      tooltip: lang == 'ta'
          ? '${term.title} என்றால் என்ன?'
          : 'What is ${term.title}?',
      visualDensity: VisualDensity.compact,
      padding: EdgeInsets.zero,
      constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
      icon: Icon(
        Icons.help_outline_rounded,
        size: size,
        color: Theme.of(context).colorScheme.primary,
      ),
      onPressed: () => showGlossarySheet(context, term),
    );
  }
}

String _safeLang(BuildContext context) {
  try {
    return context.select<ExperienceController, String>((e) => e.languageCode);
  } catch (_) {
    return 'en';
  }
}

Future<void> showGlossarySheet(BuildContext context, GlossaryTerm term) {
  final lang = _safeLang(context);
  final localized = FinancialGlossary.forLanguage(term, lang);
  final isTa = lang == 'ta';
  final scheme = Theme.of(context).colorScheme;
  Widget section(String heading, String body) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          heading,
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w800,
            color: scheme.primary,
          ),
        ),
        const SizedBox(height: 3),
        Text(body, style: const TextStyle(fontSize: 13.5, height: 1.4)),
      ],
    ),
  );

  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (ctx) => SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.of(ctx).size.height * 0.78,
        ),
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.all(20),
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    localized.title,
                    style: Theme.of(ctx).textTheme.titleLarge?.copyWith(
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                IconButton(
                  onPressed: () => Navigator.pop(ctx),
                  icon: const Icon(Icons.close_rounded),
                ),
              ],
            ),
            Text(
              localized.simpleLabel,
              style: TextStyle(
                fontSize: 13,
                color: scheme.onSurfaceVariant,
                fontWeight: FontWeight.w600,
              ),
            ),
            const Divider(height: 22),
            section(
              isTa ? '1. இதன் பொருள்' : '1. What it means',
              localized.whatItMeans,
            ),
            section(
              isTa ? '2. செயல்படும் விதம்' : '2. How it works',
              localized.howItWorks,
            ),
            section(
              isTa
                  ? '3. எளிய எடுத்துக்காட்டு'
                  : '3. Simple example (illustrative)',
              localized.example,
            ),
            section(
              isTa ? '4. முக்கிய நன்மைகள்' : '4. Key benefits',
              localized.benefits,
            ),
            section(
              isTa ? '5. முக்கிய அபாயங்கள்' : '5. Important risks',
              localized.risks,
            ),
            section(
              isTa ? '6. எப்போது பயனுள்ளது' : '6. When it may be useful',
              localized.whenUseful,
            ),
            if (localized.source != null)
              Text(
                '${isTa ? "ஆதாரம்" : "Reference"}: ${localized.source}',
                style: TextStyle(
                  fontSize: 11.5,
                  color: scheme.onSurfaceVariant,
                ),
              ),
          ],
        ),
      ),
    ),
  );
}

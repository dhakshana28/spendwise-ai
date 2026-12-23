/// Lightweight offline English + Tamil string accessor synced with `app_en.arb` / `app_ta.arb`.
/// Preserves widely recognised abbreviations (EMI, FD, RD, SIP, SWP, APR).
class AppStrings {
  AppStrings._();

  static const Map<String, Map<String, String>> _values = {
    'en': {
      'navHome': 'Home',
      'navAccounts': 'Accounts',
      'navPlanner': 'Planner',
      'navAi': 'AI',
      'navProfile': 'Profile',
      'beginnerMode': 'Beginner Mode',
      'advancedMode': 'Advanced Mode',
      'glossaryTitle': 'Financial Glossary',
      'bankBalance': 'Bank Balance',
      'cashInHand': 'Cash in Hand',
      'monthlyIncome': 'Monthly Income',
      'monthlyExpenses': 'Monthly Expenses',
      'remainingIncome': 'Remaining',
      'setupChecklist': 'First-Time Setup Checklist',
      'planPurchase': 'Buy a car, home or something else',
      'checkAffordability': 'Check whether I can afford a loan',
      'growSavings': 'Grow my savings',
      'reduceLoan': 'Reduce my existing loan',
      'planGoal': 'Plan for a future goal',
      'understandHealth': 'Understand my financial health',
      'prepareEmergencies': 'Prepare for emergencies',
      'predictExpenses': 'Predict my future expenses',
      'learnConcepts': 'Learn financial concepts',
      'plannerTitle': 'Financial Planner',
      'profileTitle': 'Profile & Settings',
      'languageLabel': 'App Language',
      'modeLabel': 'Planning Experience Mode',
    },
    'ta': {
      'navHome': 'முகப்பு',
      'navAccounts': 'கணக்குகள்',
      'navPlanner': 'திட்டமிடல்',
      'navAi': 'AI',
      'navProfile': 'சுயவிவரம்',
      'beginnerMode': 'ஆரம்ப நிலை',
      'advancedMode': 'மேம்பட்ட நிலை',
      'glossaryTitle': 'நிதிச் சொற்களஞ்சியம்',
      'bankBalance': 'வங்கி இருப்பு',
      'cashInHand': 'கையில் உள்ள பணம்',
      'monthlyIncome': 'மாத வருமானம்',
      'monthlyExpenses': 'மாத செலவுகள்',
      'remainingIncome': 'மீதமுள்ள தொகை',
      'setupChecklist': 'தொடக்க சரிபார்ப்பு பட்டியல்',
      'planPurchase': 'கார், வீடு அல்லது வேறு பொருள் வாங்க',
      'checkAffordability': 'கடன் தாங்க முடியுமா எனச் சரிபார்க்க',
      'growSavings': 'சேமிப்பை வளர்க்க',
      'reduceLoan': 'தற்போதைய கடனை குறைக்க',
      'planGoal': 'எதிர்கால இலக்கை திட்டமிட',
      'understandHealth': 'என் நிதி நிலையை அறிய',
      'prepareEmergencies': 'அவசர காலத்திற்கு தயாராக',
      'predictExpenses': 'எதிர்கால செலவுகளை கணிக்க',
      'learnConcepts': 'நிதி அடிப்படைகளை கற்க',
      'plannerTitle': 'நிதி திட்டமிடல்',
      'profileTitle': 'சுயவிவரம் & அமைப்புகள்',
      'languageLabel': 'பயன்பாட்டு மொழி',
      'modeLabel': 'திட்டமிடல் முறை',
    },
  };

  static String t(String langCode, String key) {
    final map = _values[langCode] ?? _values['en']!;
    return map[key] ?? _values['en']![key] ?? key;
  }
}

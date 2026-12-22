# SpendWise AI ProGuard / R8 Rules
# Suppress warnings for optional non-Latin Google ML Kit Text Recognition scripts
# (app strictly uses TextRecognitionScript.latin for Indian English bank statements).
-dontwarn com.google.mlkit.vision.text.chinese.**
-dontwarn com.google.mlkit.vision.text.devanagari.**
-dontwarn com.google.mlkit.vision.text.japanese.**
-dontwarn com.google.mlkit.vision.text.korean.**

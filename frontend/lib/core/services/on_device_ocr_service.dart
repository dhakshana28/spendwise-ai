import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:path_provider/path_provider.dart';
import 'package:pdfx/pdfx.dart';

/// Result returned by on-device Google ML Kit OCR extraction.
class OnDeviceOcrResult {
  final String text;
  final int pageCount;
  final bool truncatedPages;
  final List<String> warnings;

  const OnDeviceOcrResult({
    required this.text,
    required this.pageCount,
    this.truncatedPages = false,
    this.warnings = const [],
  });
}

/// Lightweight, zero-cloud-cost on-device OCR using Google ML Kit Text Recognition.
///
/// Reconstructs bank-statement rows by grouping recognized [TextLine] elements
/// with similar vertical (Y) coordinates and sorting left-to-right (X) so date,
/// narration, debit, credit, and running balance remain aligned on one row.
class OnDeviceOcrService {
  OnDeviceOcrService._();

  static final OnDeviceOcrService instance = OnDeviceOcrService._();

  static const int maxPdfPages = 20;

  bool get isSupported => !kIsWeb && (Platform.isAndroid || Platform.isIOS);

  /// Extract ordered row text from a JPG/PNG bank statement image.
  Future<OnDeviceOcrResult> extractFromImage(String imagePath) async {
    if (!isSupported) {
      throw UnsupportedError(
        'On-device ML Kit OCR is supported on Android/iOS only.',
      );
    }
    final recognizer = TextRecognizer(script: TextRecognitionScript.latin);
    try {
      final recognized = await recognizer.processImage(
        InputImage.fromFilePath(imagePath),
      );
      final rows = reconstructRows(recognized);
      return OnDeviceOcrResult(
        text: rows.join('\n'),
        pageCount: 1,
        warnings: rows.isEmpty
            ? const [
                'No readable text detected in the image. Try a sharper, well-lit photo.',
              ]
            : const [],
      );
    } finally {
      await recognizer.close();
    }
  }

  /// Rasterize up to [maxPdfPages] scanned PDF pages locally using `pdfx` and run ML Kit OCR.
  Future<OnDeviceOcrResult> extractFromPdf(String pdfPath) async {
    if (!isSupported) {
      throw UnsupportedError(
        'On-device scanned PDF OCR is supported on Android/iOS only.',
      );
    }
    final doc = await PdfDocument.openFile(pdfPath);
    final recognizer = TextRecognizer(script: TextRecognitionScript.latin);
    final tempDir = await getTemporaryDirectory();
    final collectedLines = <String>[];
    final warnings = <String>[];

    try {
      final totalPages = doc.pagesCount;
      final pagesToRead = totalPages > maxPdfPages ? maxPdfPages : totalPages;
      final truncated = totalPages > maxPdfPages;
      if (truncated) {
        warnings.add(
          'Scanned PDF has $totalPages pages; on-device OCR processed the first $maxPdfPages pages to protect memory.',
        );
      }

      for (var pageNum = 1; pageNum <= pagesToRead; pageNum++) {
        final page = await doc.getPage(pageNum);
        File? tempFile;
        try {
          // Target ~1400px width for crisp digits without exhausting mobile RAM
          final scale = page.width > 0
              ? (1400.0 / page.width).clamp(1.2, 2.5)
              : 2.0;
          final rendered = await page.render(
            width: page.width * scale,
            height: page.height * scale,
            format: PdfPageImageFormat.png,
            backgroundColor: '#FFFFFF',
          );
          if (rendered == null) continue;

          tempFile = File(
            '${tempDir.path}/sw_ocr_p${pageNum}_${DateTime.now().microsecondsSinceEpoch}.png',
          );
          await tempFile.writeAsBytes(rendered.bytes, flush: true);

          final recognized = await recognizer.processImage(
            InputImage.fromFilePath(tempFile.path),
          );
          collectedLines.addAll(reconstructRows(recognized));
        } finally {
          await page.close();
          if (tempFile != null && await tempFile.exists()) {
            try {
              await tempFile.delete();
            } catch (_) {}
          }
        }
      }

      if (collectedLines.isEmpty) {
        warnings.add(
          'No readable text detected across $pagesToRead scanned page(s).',
        );
      }
      return OnDeviceOcrResult(
        text: collectedLines.join('\n'),
        pageCount: pagesToRead,
        truncatedPages: truncated,
        warnings: warnings,
      );
    } finally {
      await recognizer.close();
      await doc.close();
    }
  }

  /// Groups ML Kit [TextLine] items sharing similar Y midpoints into horizontal rows.
  static List<String> reconstructRows(RecognizedText recognized) {
    final allLines = <TextLine>[];
    for (final block in recognized.blocks) {
      allLines.addAll(block.lines);
    }
    if (allLines.isEmpty) return const [];

    // Estimate vertical tolerance from median line height
    final heights =
        allLines.map((l) => l.boundingBox.height).where((h) => h > 0).toList()
          ..sort();
    final medianH = heights.isNotEmpty ? heights[heights.length ~/ 2] : 18.0;
    final yTolerance = (medianH * 0.6).clamp(8.0, 24.0);

    allLines.sort((a, b) {
      final ay = a.boundingBox.center.dy;
      final by = b.boundingBox.center.dy;
      return ay.compareTo(by);
    });

    final rowBuckets = <List<TextLine>>[];
    final rowCenters = <double>[];

    for (final line in allLines) {
      final cy = line.boundingBox.center.dy;
      int? matchIdx;
      for (var i = rowBuckets.length - 1; i >= 0; i--) {
        if ((cy - rowCenters[i]).abs() <= yTolerance) {
          matchIdx = i;
          break;
        }
        if (cy - rowCenters[i] > yTolerance * 2) break;
      }
      if (matchIdx != null) {
        rowBuckets[matchIdx].add(line);
        rowCenters[matchIdx] =
            rowBuckets[matchIdx]
                .map((e) => e.boundingBox.center.dy)
                .reduce((a, b) => a + b) /
            rowBuckets[matchIdx].length;
      } else {
        rowBuckets.add([line]);
        rowCenters.add(cy);
      }
    }

    return rowBuckets
        .map((bucket) {
          bucket.sort(
            (a, b) => a.boundingBox.left.compareTo(b.boundingBox.left),
          );
          return bucket
              .map((l) => l.text.trim())
              .where((t) => t.isNotEmpty)
              .join('   ');
        })
        .where((row) => row.isNotEmpty)
        .toList();
  }
}

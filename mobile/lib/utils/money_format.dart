import 'package:intl/intl.dart';

/// "EUR 2,450.00" from an API amount; "-" when there is none.
String formatMoney(Object? amount, [Object? currencyCode]) {
  final value = amount is num ? amount : num.tryParse('${amount ?? ''}');
  if (value == null) return '-';
  final text = NumberFormat('#,##0.00', 'en').format(value);
  final code = '${currencyCode ?? ''}'.trim();
  return code.isEmpty ? text : '$code $text';
}

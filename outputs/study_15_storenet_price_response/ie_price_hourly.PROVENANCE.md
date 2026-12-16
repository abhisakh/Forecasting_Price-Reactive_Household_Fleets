PROVENANCE — ie_price_hourly.csv
================================

Source
------
Ember, European hourly wholesale price file for the SEM day-ahead market
(SEMOpx), via Ember's Electricity Data Explorer.
  Ember Energy Research CIC — https://ember-energy.org/data/electricity-data-explorer
  Licensed CC-BY-4.0: https://creativecommons.org/licenses/by/4.0/

Attribution (as required by the licence)
----------------------------------------
  "SEM day-ahead wholesale price (SEMOpx), sourced from Ember's European hourly
   wholesale price file, licensed CC-BY-4.0."
  Ember: https://ember-energy.org/data/electricity-data-explorer

What was changed
----------------
The source file is the hourly price series with a timestamp column. This file is
that series processed as follows:
  - the timestamp column was renamed to "Datetime (UTC)" and normalised to UTC;
  - the price column was renamed to "price_eur_mwh";
  - no values were altered, interpolated, filtered or resampled.

The underlying series is published by Ember for the SEM (Ireland) market and is
the day-ahead price used as the price signal in Study 15. The raw file lives in
`data/external/ember/United Kingdom.csv` and is not tracked; this processed copy
is tracked because it is the evidence behind the numbers quoted in the findings.

Licence compatibility note
--------------------------
The licence of this file is Ember's CC-BY-4.0. It is NOT covered by the
repository's own all-rights-reserved licence, which applies to the code, the
documentation and the analysis. The terms here are the terms Ember grants.

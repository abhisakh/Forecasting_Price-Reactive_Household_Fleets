The batteries your forecast can't see: finding Germany's price-following herd from smart-meter data

On 1 October 2026 the Bundesnetzagentur decided its MiSpeL rules (Az. 618-25-02): a home battery or a bidirectional charge point may now use grid and solar power together and follow market signals without losing EEG support. So price-responsive devices multiply behind meters, each one steered by software on the public price rather than a fixed night tariff. The regulator recorded the risk itself: price-driven synchronisation can intensify network congestion.

Two 2026 papers bracket that risk: Fraunhofer ISE shows growing storage moving the day-ahead prices themselves, and Hirth (Hertie School/Neon) shows simulations that treat prices as exogenous get the sign wrong - predicting an 83% rise in the import peak where the same fleet, once its own effect on prices counts, reduces it.

For a supplier this is financial. It cannot see or control these devices, but pays the imbalance price (reBAP) every quarter-hour its forecast is wrong: measured here, a one-way battery moves 1.44 MWh/yr against the grid, a two-way battery 6.66.

So I did not build a bigger load model. A price-following battery is a known control behaviour on a known public price, and different home-battery software follows different principles. So I model the behaviour: a library of documented control patterns whose counts and settings are learned from meter data alone. That yields what a load model cannot - how many price-responsive devices sit behind each meter, and which kind each one is - making the charge flows, and the reBAP position, forecastable.

Measured on real UK smart meters (Weave, Oct-Dec 2024): 20 injected price-aware batteries recovered as 19.0 devices (95.1% recall), 10 EVs as 11.1, and 3 false alarms across 600 control groups (0.50%). At 400 devices in one German balancing group, a price-aware forecast removes 1,257 MWh and EUR 63,658 of annual reBAP exposure - though because the fleet moves the price it settles against, that advantage shrinks with scale.

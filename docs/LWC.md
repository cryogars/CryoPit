# Liquid water content

How much of the snow is water, in percent of its volume. The sensor does not
measure that. It measures *permittivity*, how the snow responds to an electric
field, and CryoPit works out the water from it.

It needs three things: your reading, the sensor you chose, and the density of the
interval with the same top, to half a centimeter. CryoPit shows the result beside
each reading as you type. If the sensor or the density is missing, the file has
`-9999`, which means no value. The file also names the formula used.

## The formulas

ε is the permittivity, ρ the dry snow density in g/cm³, and W the liquid
water in % by volume.

**SLF SnowPro-40 and -30:** Denoth (1989), SnowPro manual Eq. 2

    ε = 1 + 1.92ρ + 0.44ρ² + 0.206W + 0.0046W²

**SLF SnowPro-17:** SnowPro manual Eq. 3 and 4. The density gives x, the
dry snow's ε − 1; W follows from Δε = ε − 1 − x, the reading's rise above it.

    ρ (kg/m³) = −59.938x² + 586.514x
    W = 0.271Δε³ − 2.688Δε² + 10.337Δε

**A2 Photonic WISe:** its manual, as the SnowEx user guides give it

    ε = 1 + 1.202ρ + 0.983ρ² + 0.213W

The density is the cutter's, water included, so CryoPit takes out the water
found (10 kg/m³ per %) and solves again, five times, as SnowEx does. Below
zero is dry snow, written 0.0. The code is `cryopit/lwc.py`.

Above 20 % is beyond the sensor: the SnowPro manual gives each SnowPro a
moisture range of 0–20 % by volume (p. 4). CryoPit shows "> 20 %" and the file
-9999, as its `# LWC-vol Range` line says; the reading itself is kept. No
source gives the WISe's range yet, so it is held to the same 20 %.

## Notes

- SLF's ISSW 2023 paper prints 0.187 and 0.0045 in Denoth's relation, which
  gives 7–10 % more water. CryoPit follows the manual.
- The manual prints Eq. 3 in ε, but its chart's axis is ε − 1, which puts
  air at zero density.
- SnowEx writes the WISe's 0.213W as 21.3W, with W a fraction.

## Sources

- [SLF SnowPro User Manual 3.01](https://snow-sen.com/wp-content/uploads/2026/12/2026-SnowPro-User-Manual.pdf), FPGA Company with SLF, 2026, pp. 4, 5 and 7
- [SnowEx23 snow pit user guide](https://nsidc.org/sites/default/files/documents/user-guide/snex23_mar23_sp-v001-userguide.pdf), NSIDC
- [Wolfsperger et al., ISSW 2023, P3.52](https://arc.lib.montana.edu/snow-science/objects/ISSW2023_P3.52.pdf)

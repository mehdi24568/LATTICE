# Sample dataset

[manifest.json](manifest.json) describes the dataset behind the numbers in the documentation: 360 orthogrid panels in
aluminium 6061-T6, solved by the LATTICE frame model under 2 kPa with simply supported edges. 300 lie inside the design
ranges and 60 outside. They are calculated values, not measurements.

The table itself is generated, so it is not stored in the repository. To recreate it, run the full sample study as shown
in the [README](../README.md#first-demonstration), without `--quick`. Or open the sample project, go to Dataset and choose
*Generate dataset* with the default settings, which takes about half a minute.

The version shown on the Dataset page should be `989875503a6a`, the content hash in the manifest. It was reproduced on the
development computer. Another processor or library version may change late digits and therefore the hash.

Columns are described in [ARCHITECTURE.md](../docs/ARCHITECTURE.md#dataset-schema).

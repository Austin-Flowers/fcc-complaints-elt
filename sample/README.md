# Sample

Every FCC complaint whose ticket number ends in 00, cut from a full download by
`scripts/make_sample.py`: 1 % of the data, real rows, in the pipeline's own landing format and split
into two loads.

Two things differ from the source. The local part of phone numbers is replaced (`512-555-0142`),
because a spoofed caller ID often belongs to someone who has nothing to do with the call. And the
load dates in the folder names are part of the example, not the day the rows were downloaded.

Source: [CGB - Consumer Complaints Data](https://opendata.fcc.gov/d/3xyp-aqkj), Federal
Communications Commission, public domain.

"""Offline source replay. An optional local sky snapshot is not distributed."""
from pathlib import Path
import argparse,json
from nymrel_labs.core import SCHEMA, run, verify_report,canonical
from nymrel_labs.ui import render
ROOT=Path(__file__).resolve().parent
def read(name):
    return json.loads((ROOT/name).read_text())
def synthetic_sky():
    def row(i,flux):
        return {"r:diaObjectId":"100000000000000001","r:diaSourceId":str(200000000000000000+i+1),"r:midpointMjdTai":62000+i,"r:band":"r","r:psfFlux":flux,"r:psfFluxErr":2.0,"r:glint_trail":False}
    return [row(i,100) for i in range(8)]+[row(8,160),row(9,170)]
def main():
    p=argparse.ArgumentParser();p.add_argument("--output-dir",type=Path,required=True);p.add_argument("--sky-raw",type=Path);a=p.parse_args()
    if a.output_dir.exists():p.error("Output directory must not already exist")
    a.output_dir.mkdir(parents=True)
    from lanes.earth.lane import load_fixture
    datasets=[
        ("sky","synthetic",synthetic_sky(),"Synthetic sky replay","https://example.org/fictional","synthetic","Fictional acceptance fixture; no observed astronomical event.","2026-12-31T08:00:00Z"),
        ("earth","public_observed",load_fixture(),"NASA POWER / GMAO MERRA-2","https://power.larc.nasa.gov/","open","NASA POWER attribution and CC BY 4.0; reanalysis grid data; known-event replay, not emergency warning.","2026-12-31T08:05:00Z"),
        ("materials","public_metadata",read("lanes/materials/public-sample.json"),"DOE, OSTI, USGS numerical reference observations","https://www.energy.gov/","open","Selected factual values with individual source links, not novel materials or lab evidence.","2026-12-31T08:05:00Z"),
        ("biodiversity","public_observed",read("lanes/biodiversity/fixtures/gbif_blm_2017_2022.json"),"GBIF / BLM country-level count data","https://www.gbif.org/","open","CC0 source dataset; record counts only; insufficient sampling is not species absence.","2026-12-31T08:05:52Z"),
        ("connections","public_metadata",read("lanes/connections/real_crossref_snapshot.json")["records"],"Crossref bibliographic metadata","https://api.crossref.org/","open","Convenience cohort of DOI/title/venue/year facts; no abstract/full text or evaluated scientific claims.","2026-12-31T08:07:16Z"),
        ("history","public_metadata",read("lanes/history/fixtures/loc_seattle_metadata.json"),"Library of Congress catalogue metadata","https://www.loc.gov/","open","Factual historical metadata only; no images; indexed catalogue, not live API.","2026-12-31T08:07:00Z"),
    ]
    if a.sky_raw:
        datasets[0]=("sky","public_observed",json.loads(a.sky_raw.read_text()),"Local Rubin LSST/Fink snapshot","https://lsst.fink-portal.org/","restricted","Local-only snapshot. Source data retained separately; no claim of new objects.","2026-12-31T08:04:48Z")
    reports=[]
    for lane,kind,records,name,url,rights,note,ts in datasets:
        envelope=dict(schema=SCHEMA,lane=lane,observation_kind=kind,source=dict(name=name,url=url,redistribution=rights,rights_note=note,accessed_at=ts),records=records)
        report=run(lane,envelope)
        assert verify_report(report)
        (a.output_dir/f"{lane}.json").write_bytes(canonical(report)+b"\n")
        reports.append(report)
        print(lane,len(records),len(report["candidates"]),report["run_id"])
    (a.output_dir/"workbench.html").write_text(render(reports),encoding="utf8")
if __name__=="__main__": main()

"""Integrate saved NOAA current predictions; no network requests.

Usage: python scripts/measure_tidal_excursions.py prediction.json [...]
NOAA metric current predictions are cm/s; integrate the signed major-axis velocity
between successive zeroes, linearly interpolating slack, using trapezoids. Omit
partial cycles at the file edges. Values describe predicted advection at a station's
measurement bin, not contaminant decay, bank mixing or a guarantee for other dates.
"""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
from build.tidal_outfalls import excursions


def summarize(path):
    prediction=json.loads(Path(path).read_text())['current_predictions']
    if prediction['units']!='meters, cm/s':raise ValueError('Expected NOAA metric current predictions (cm/s)')
    rows=prediction['cp'];cycles=excursions(rows)
    return {'file':Path(path).name,'bin':rows[0]['Bin'],'depth_m':float(rows[0]['Depth']),
            'predictions':len(rows),'complete_excursions':len(cycles),
            'max_flood_km':max(x['km'] for x in cycles if x['direction']=='flood'),
            'max_ebb_km':max(x['km'] for x in cycles if x['direction']=='ebb'),
            'largest':max(cycles,key=lambda x:x['km'])}

if __name__=='__main__':
    print(json.dumps([summarize(p) for p in sys.argv[1:]],indent=2))

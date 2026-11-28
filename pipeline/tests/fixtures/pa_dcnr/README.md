DCNR advisory JSON fetched Nov. 28, 2026 through the approved datacenter proxy.
Each filename is the park's icsorg API ID. Rows are selected from
https://services.dcnr.pa.gov/ParkAddresses/api/ParkAdvisory/get?id=<id>:

- 6114: Little Pine beach closure (storm damage and sedimentation).
- 6401: Frances Slocum cyanobacteria warning.
- 6420: Tobyhanna future drawdown notice.
- 6118: Poe Valley smoke-free beach notice, excluded from swimming actions.
- 6422: Nockamixon standing lake swimming prohibition.

Message and IsAlert are unchanged. The source supplies no structured dates or
coordinates. Test notices with explicit dates, times, volumes and a point are
synthetic and labelled as such in test_pa_dcnr.py; they are not historical DCNR
records. Park-office coordinates are never used as beach coordinates.

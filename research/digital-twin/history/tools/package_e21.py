from pathlib import Path
import json,csv,hashlib,zipfile,tempfile,subprocess,shutil
R=Path(__file__).resolve().parents[4];O=R/'research/digital-twin/history/E21_PHYSICAL_IDENTIFICATION_EVIDENCE'
def write(n,s):(O/n).write_text(s,encoding='utf-8')
dec='''# Quyết định E21

1. Capacity hiện tại: **NO_GO cho tuyên bố physical fidelity**; giữ baseline giả thuyết, không thay hệ số theo return.
2. Ensemble hiện tại: **NO_GO cho diễn giải phân bố capacity thực**. Có thể giữ chín nhãn như sensitivity; original/refit gần trùng, không phải chín mẫu độc lập. Không đổi sampling hoặc bỏ LOO37bac trong nhiệm vụ này.
3. Correction: **GO giữ E20 theo quyết định nghiên cứu được cung cấp; NO_GO promote correction vật lý mới hoặc QoS refit**. Chưa có exact E20 source để cung cấp bản tích hợp Kaggle đã xác minh; không thay bằng prototype E11.
4. Đo vật lý bổ sung: **GO về nhu cầu khoa học và thiết kế; NO_GO thực thi hiện tại**. Chưa có authorization, live capacity proof hoặc factorial orchestration được kiểm thử.
5. Fresh Predictive PPO: **NO_GO** trước khi giải quyết nhận dạng capacity/complementarity. Không cần thêm PPO để giải quyết blocker này.

Blocker nhỏ nhất là thiếu matched factorial starts/completions/resource response ở đủ mức tải để phân biệt dưới tải với plateau. Cần adapter campaign trên collectors hiện có, kiểm thử mock và phê duyệt riêng trước thu thập. Exact registry/source E19/E20 và Master R6 còn thiếu tại checkout; bằng chứng supervisor được chấp nhận với nhãn external, không yêu cầu checkpoint PPO.
'''
write('EXECUTIVE_DECISION_VI.md',dec)
write('REPORT_VI.md','''# E21 — nhận dạng capacity và correction theo bằng chứng

Nhiệm vụ hoàn thành phân tích offline khả thi trong phạm vi nguồn hiện có; chưa hoàn tất executor live hoặc khôi phục artifact không có trong checkout. Không train/load PPO, không retrain GAT–GRU, không mở sealed TEST, không cluster/load generation. Mọi source gốc giữ nguyên.

## Kết quả mới

Tái dựng 9 nhãn original+refit+7LOO: 99 hàng tham số, 36 cấu hình factorial tĩnh. LOO37bac frontend 51,27168 (−1,01%), currency 46,48251 (−9,39%) client-equivalent/s/replica; held-out CPU MAE 0,03334 và 0,11317 cores. Đây là extrapolation của CPU demand, không saturation thực. Bốn hash trace development trùng fit. Chín nhãn không tạo empirical posterior; uniform sampling chỉ là sensitivity assumption.

Nominal global-min cho gain frontend riêng=0, currency riêng=0,494851, cùng tăng=51,297570; interaction=50,802719 client-equivalent/s. Ba kiểm thử giải tích PASS. Complementarity mạnh có thể xuất hiện thuần túy từ min; kết quả này không chứng minh hệ thống thật có cùng tương tác. Giữ đủ 10 service điều khiển và Redis cố định.

E16-P0 đã cho 7 snapshot frontend, 36 currency gần CPU limit với stable-replica proxy; không phải duration plateau độc lập. Tỷ lệ throttled periods không phải phần CPU mất. CPU fit rank/conditioning tốt không xác nhận ngoại suy limit. Completion throughput khác offered arrivals, planned sessions, sampled spans; không coi thiếu metric là 0. D1 pre/post, D2 workload-changing phases và D3 một recommendation UP/HOLD chưa nhận dạng factorial frontend/currency hoặc drain effects.

E20 mean abs return impact 0,005222, không đảo hạng 144 comparison là bằng chứng external được giữ, không chạy lại. Không có lý do promote QoS refit hay sửa reward. E21 không tạo patch vật lý suy đoán; bản correction E20 cần source exact trước Kaggle integration.

## Thiết kế tiếp theo

32 arm chuẩn bị offline: NHPP/Pareto × 2 seed độc lập × 2 mức tải × 4 replica configurations, 8 trace-matched blocks, thứ tự randomized. Khoảng 28.800 giây chưa gồm initialization. Hai mức 0,5/1,0 là design, chưa biết có bracket saturation; phải mở rộng theo tiêu chí đăng ký trước nếu không bracket. Hai seed không đủ CI tin cậy; không coi initial 8 arm là đủ. Dry-run trace matching PASS; analysis synthetic interaction test PASS. Không chạy live. Collector hiện tại chưa hỗ trợ verified arbitrary factorial orchestration; đây là phần còn phải implement/mock-test, không có lệnh execute giả.

## Nguồn và tái lập

CAPACITY_AUDIT chứa script portable và bảng E16 đầu vào; VALIDATION/structural_identification.py có exact calibration snapshot. MEASUREMENT_PROTOCOL có prepare/analysis/source generators và traces. SOURCE_SNAPSHOT/prior giữ kết quả lịch sử với provenance. Các báo cáo nhánh mô tả đơn vị, assumptions và limitations. Manifest ghi hashes/commit; worktree có thay đổi sẵn nên commit không đại diện toàn nội dung, hashes là nguồn nhận diện cụ thể.

Xem EXECUTIVE_DECISION_VI.md cho năm verdict riêng; EXPERIMENT_LINEAGE.md phân biệt lịch sử xác minh trong repo với E17–E20 external. Chưa tìm Master R6 không được diễn giải là đã khôi phục toàn bộ lineage.
''')
write('NEXT_EXPERIMENT_SPEC.md','''# Thực nghiệm tiếp theo
Không train PPO. Chạy offline `python MEASUREMENT_PROTOCOL/prepare_campaign.py` và `python MEASUREMENT_PROTOCOL/analyze_factorial.py --self-test` theo hướng dẫn nhánh. Khóa manifest/traces; implement adapter orchestration cho 4 configs với precondition/readiness/generation/UID, physical CPU-memory-placement proof, abort và restore. Mock-test partial failure/timeout/restoration trước xin phép live.
Sau authorization riêng: matched factorial tại đủ mức tải, randomize trong block, ghi actual starts/ends/errors/inflight, CPU app+sidecar, raw throttled/total periods, Ready/Available và transitions. Phân tích interaction theo seed/block, không bootstrap bins độc lập. Chỉ xác nhận plateau khi offered tăng nhưng completion ổn định kèm backlog/latency tăng dưới offered population tương đương và resource constraints được chứng minh. Nếu hai load levels không bracket, mở rộng predeclared adaptive load design với safety gate; không tự suy capacity từ q99 hoặc limit/slope. Triển khai specification chi tiết và numerical safety proposals trong MEASUREMENT_PROTOCOL/PROTOCOL_VI.md; chưa phải authorization.
''')
rows=[('E21-C01','Nine-label reconstruction','derived model','CAPACITY_AUDIT/E21-C07_nine_reconstructed_parameters.csv','E19 exact registry unverified'),('E21-C02','Complementarity','sim analytical','CAPACITY_AUDIT/E21-C03_complementarity.csv','not measured physical interaction'),('E21-S01','Nominal action cliff','sim analytical','STRUCTURAL_AUDIT/E21-S02_tests.json','3 analytic tests only'),('E21-P01','Campaign preparation','unexecuted plan','MEASUREMENT_PROTOCOL/E21-P02_dry_run.json','live adapter incomplete'),('E21-X01','E17-E20 findings','external supplied','external_evidence.json','not reexecuted'),('E21-H01','Prior real evidence','derived real','SOURCE_SNAPSHOT/prior/E16_saturation_evidence.csv','not plateau identification')]
with (O/'EVIDENCE_MATRIX.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.writer(f);w.writerow(['id','claim','classification','artifact','limitation']);w.writerows(rows)
shutil.copy2(__file__,O/'VALIDATION/package_e21.py')
files=[p for p in O.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc' and p.name!='MANIFEST.json']
manifest=dict(source_commit='6b193b9c5f30d84be3463cd2fa65621ee00ff659',worktree='dirty existing modifications preserved',execution_status='offline diagnostics executed; live campaign not executed',dataset_provenance='E16-P0 derived TRAIN summaries, E11 calibration; E17-E20 user-supplied external',blockers=['physical plateau and factorial response unidentified','exact E19/E20 registration/source and Master R6 unavailable','live orchestration adapter not verified'],files={p.relative_to(O).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
write('MANIFEST.json',json.dumps(manifest,ensure_ascii=False,indent=2))
zpath=R/'artifacts/handoffs/digital-twin/E21_PHYSICAL_IDENTIFICATION_EVIDENCE.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
 for p in files+[O/'MANIFEST.json']:z.write(p,p.relative_to(O))
with zipfile.ZipFile(zpath) as z,tempfile.TemporaryDirectory() as t:
 assert z.testzip() is None;assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in z.namelist());z.extractall(t);assert all(hashlib.sha256((Path(t)/k).read_bytes()).hexdigest()==v for k,v in manifest['files'].items())
print(json.dumps(dict(files=len(files),zip_bytes=zpath.stat().st_size,verified=True)))

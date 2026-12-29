/* Review-only panel for the local video editor. */
(() => {
    'use strict';
    const panel = $('cleanupPanel'), toggle = $('cleanupToggle'), stage = $('stage'), layer = $('cleanupLayer');
    const evidence = $('cleanupEvidence'), workspace = document.querySelector('main');
    const timelineFields = $('cleanupTimelineFields'), tabs = $('cleanupTabs');
    const tabButtons = [...tabs.querySelectorAll('[role=tab]')], subtitlePanel = $('subtitlePanel');
    const workspaceVisible = ['cleanupStageHead', 'cleanupGeometry', 'cleanupInspectorHead', 'cleanupTabs', 'cleanupMessage', 'cleanupTimelineFields'];
    let workspaceOpen = false;

    function showTab(active, focus = false) {
        for (const button of tabButtons) {
            const selected = button === active;
            button.tabIndex = selected ? 0 : -1;
            button.setAttribute('aria-selected', String(selected));
            $(button.getAttribute('aria-controls')).hidden = !selected;
        }
        if (focus) active.focus();
    }
    for (const [index, button] of tabButtons.entries()) {
        button.onclick = () => showTab(button);
        button.onkeydown = event => {
            const last = tabButtons.length - 1;
            const next = {ArrowLeft:(index + last) % tabButtons.length, ArrowRight:(index + 1) % tabButtons.length, Home:0, End:last}[event.key];
            if (next === undefined) return;
            event.preventDefault();
            showTab(tabButtons[next], true);
        };
    }
    const region = Object.assign(document.createElement('div'), {className: 'region'});
    const effect = Object.assign(document.createElement('div'), {className: 'effect'});
    const image = Object.assign(document.createElement('img'), {alt: ''});
    effect.append(image);
    layer.append(effect, region);
    const kinds = {logo:'Logo', text:'Chữ trên hình', ad:'Nghi quảng cáo', map:'Khung gần mẫu bản đồ', content:'Nội dung cần che'};
    const statuses = {pending:'Chờ duyệt', approved:'Đã duyệt', skipped:'Bỏ qua'};
    const actions = {blur:'Làm mờ', cover:'Che kín', cut:'Cắt bỏ', logo:'Làm mờ và đặt logo', overlay:'Chèn ảnh, không làm mờ'};
    const approveButtons = [...$('cleanupApprove').querySelectorAll('button')];
    let state = null, currentId = null, marks = new Set(), rect = null;
    let selectedImageId = '';
    const imagePicker = $('cleanupImagePicker');
    let drawing = false, drag = null, pending = false, polling = null;
    let refreshId = 0, backgroundRefresh = false;
    let mediaFailed = Boolean(v.error);
    let evidenceTime = null, moving = false, trim = null, center = 0, baseItem = null;
    let newRange = null, explicitNew = false, trackWidth = 0;
    const ruler = $('cleanupRuler'), trimLane = $('cleanupTrimLane'), tracks = $('cleanupTracks');
    const handles = [$('cleanupTrimStart'), $('cleanupTrimEnd')];
    const visual = item => item?.status === 'approved' && ['blur', 'cover', 'logo', 'overlay'].includes(item.action);
    const editable = item => item?.status === 'pending' || visual(item);
    const clamp = (n, low, high) => Math.min(high, Math.max(low, n));
    const round = n => Math.round(n * 10000) / 10000;
    const sameItem = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    const discardCleanup = () => !pending && (!itemDirty() || window.confirm('Bỏ chỉnh sửa hiệu ứng chưa lưu?'));
    window.addEventListener('beforeunload', event => {
        if (!closed && (pending || itemDirty())) {
            event.preventDefault();
            event.returnValue = '';
        }
    });
    $('finish').addEventListener('click', event => {
        if (!discardCleanup()) event.stopImmediatePropagation();
    }, true);

    const mediaReady = () => !mediaFailed && v.readyState >= 2 && v.videoWidth && v.videoHeight;
    const current = () => state?.items.find(item => item.id === currentId);
    const selectedItems = () => state?.items.filter(item => marks.has(item.id)) || [];
    const rectKey = box => box && [box.x, box.y, box.w, box.h].join(',');
    function itemDirty() {
        const item = current();
        if (!item) return explicitNew || !!rect || (newRange ?
            $('cleanupStart').value !== newRange.start || $('cleanupEnd').value !== newRange.end || $('cleanupKind').value !== 'content' :
            !!($('cleanupStart').value || $('cleanupEnd').value || $('cleanupKind').value !== 'content'));
        if (!baseItem || baseItem.id !== item.id || !editable(baseItem)) return false;
        try {
            const range = times();
            return baseItem.start_ms !== range.start_ms || baseItem.end_ms !== range.end_ms ||
                baseItem.kind !== $('cleanupKind').value || rectKey(baseItem.rect) !== rectKey(rect);
        } catch { return true; }
    }
    const assetURL = id => 'cleanup/asset/' + encodeURIComponent(id);
    const imageAssets = () => state?.images || [];
    const imageAsset = id => imageAssets().find(asset => asset.id === id);
    const itemName = item => imageAsset(item.image_id)?.label || kinds[item.kind];
    const previewAssetId = action => (action === 'overlay' && baseItem?.image_id) || state?.logo;
    const ms = n => stamp(n / 1000);
    const message = (text = '', error = false) => {
        $('cleanupMessage').textContent = text;
        $('cleanupMessage').classList.toggle('error', error);
    };

    function viewport() {
        const total = state.duration_ms, span = Math.min(total, Number($('cleanupZoom').value) || total);
        return {start:clamp(Math.round(center - span / 2), 0, total - span), span};
    }

    const position = (time, view) => clamp((time - view.start) / view.span * 100, 0, 100);

    function setRange(start, end) {
        $('cleanupStart').value = ms(start);
        $('cleanupEnd').value = ms(end);
        controls();
        paint();
    }

    function paintTimeline() {
        if (!state || !workspaceOpen) return;
        const view = viewport(), now = toMs(v.currentTime), playhead = $('cleanupPlayhead');
        timelineFields.style.setProperty('--gutter', `${tracks.offsetWidth - tracks.clientWidth}px`);
        playhead.hidden = now < view.start || now > view.start + view.span;
        $('cleanupPlayheadLine').style.left = `${position(now, view)}%`;
        let range;
        try { range = times(); } catch { /* Leave invalid inputs editable. */ }
        $('cleanupTrimBlock').hidden = !range;
        for (const handle of handles) handle.hidden = !range;
        $('cleanupTrimRange').textContent = range ? `${current() ? 'Đoạn đang xem' : 'Khoảng mục mới'} · ${ms(range.start_ms)} – ${ms(range.end_ms)}` : 'Nhập mốc hợp lệ để chỉnh khoảng.';
        if (!range) return;
        const a = position(range.start_ms, view), b = position(range.end_ms, view);
        $('cleanupTrimBlock').hidden = a === b;
        $('cleanupTrimBlock').style.left = `${a}%`;
        $('cleanupTrimBlock').style.width = `${b-a}%`;
        const width = trimLane.clientWidth;
        const handleX = percent => clamp(percent * width / 100, 6, width - 6);
        trimLane.classList.toggle('split-handles', handleX(b) - handleX(a) < 12);
        for (const [i, time] of [range.start_ms, range.end_ms].entries()) {
            const handle = handles[i];
            handle.hidden = time < view.start || time > view.start + view.span;
            handle.style.left = `clamp(6px, ${position(time, view)}%, calc(100% - 6px))`;
            handle.title = `${i ? 'Mốc cuối' : 'Mốc đầu'}: ${ms(time)}`;
            handle.setAttribute('aria-label', handle.title);
        }
    }

    const trackOrder = [['source','Video nguồn'], ['subtitles','Phụ đề Việt'], ['mask','Vùng che / mờ'],
        ['asset','Logo / ảnh'], ['cut','Cắt bỏ'], ['proposal','Đề xuất']];
    const actionTrack = {blur:'mask', cover:'mask', logo:'asset', overlay:'asset', cut:'cut'};
    const make = (tag, className, textContent = '') => Object.assign(document.createElement(tag), {className, textContent});
    const newLane = () => make('div', 'cleanupLane');

    function placeClip(group, clip, start, end, view) {
        const a = position(start, view), b = position(end, view);
        if (b <= a) return;
        // Lanes pack actual hit targets, including the minimum width and edge clamp.
        const width = trackWidth;
        const left = Math.min(a * width / 100, width - 8);
        const right = left + Math.max((b - a) * width / 100, 8);
        const free = group.ends.findIndex(x => x <= left + 1e-6);
        const lane = free < 0 ? group.ends.length : free;
        if (!group.lanes[lane]) group.lanes[lane] = newLane();
        group.ends[lane] = right;
        clip.style.left = `min(${a}%, calc(100% - 8px))`;
        clip.style.width = `${b-a}%`;
        group.lanes[lane].append(clip);
    }

    function renderTracks() {
        if (!state || !workspaceOpen) return;
        trackWidth = Math.max(8, ruler.getBoundingClientRect().width);
        const view = viewport(), groups = new Map(trackOrder.map(([key, label]) => [key, {label, lanes:[newLane()], ends:[]}]));
        const ticks = [];
        for (let index = 0; index <= 4; index++) {
            const tick = make('span', 'ruler-tick', ms(Math.round(view.start + view.span * index / 4)));
            tick.style.left = `${index * 25}%`;
            ticks.push(tick);
        }
        $('cleanupTicks').replaceChildren(...ticks);
        const source = make('span', 'cleanupSourceClip', $('filename').textContent);
        source.title = `${source.textContent} · ${ms(state.duration_ms)}`;
        groups.get('source').lanes[0].append(source);
        const viewEnd = view.start + view.span;
        const orderedCues = cues.map((cue, index) => ({cue, index})).sort((a, b) => a.cue.start - b.cue.start);
        for (const {cue, index} of orderedCues) {
            const start = toMs(cue.start), end = toMs(cue.end);
            if (start >= viewEnd) break;
            if (end <= view.start) continue;
            const clip = make('button', 'cleanupSubtitleClip', cue.text);
            clip.title = `Câu ${index + 1} · ${ms(start)} – ${ms(end)} · ${cue.text}`;
            clip.dataset.cue = String(index);
            clip.setAttribute('aria-label', clip.title);
            clip.setAttribute('aria-pressed', String(index === selected));
            clip.onclick = () => { if (select(index)) showTab($('subtitlesTab')); };
            placeClip(groups.get('subtitles'), clip, start, end, view);
        }
        for (const item of [...state.items].sort((a, b) => a.start_ms - b.start_ms)) {
            const name = item.image_id ? itemName(item) : actions[item.action] || kinds[item.kind];
            const clip = make('button', 'cleanupClip', name);
            clip.title = `${name} · ${ms(item.start_ms)} – ${ms(item.end_ms)} · ${statuses[item.status]}`;
            clip.dataset.action = item.action || '';
            clip.dataset.status = item.status;
            clip.dataset.item = item.id;
            clip.setAttribute('aria-label', clip.title);
            clip.setAttribute('aria-pressed', String(item.id === currentId));
            clip.onclick = () => openItem(item, true);
            const key = actionTrack[item.action] || 'proposal';
            placeClip(groups.get(key), clip, item.start_ms, item.end_ms, view);
        }
        const fragment = document.createDocumentFragment();
        for (const [key, {label, lanes}] of groups) {
            const track = make('div', 'cleanupTrack'), stack = make('div', 'cleanupLaneStack');
            track.dataset.track = key;
            stack.append(...lanes);
            track.append(make('h3', 'cleanupTrackLabel', label), stack);
            fragment.append(track);
        }
        const scroll = tracks.scrollTop, focused = tracks.contains(document.activeElement) && document.activeElement.dataset;
        tracks.replaceChildren(fragment);
        tracks.scrollTop = scroll;
        if (focused) [...tracks.querySelectorAll('button')].find(clip =>
            focused.item ? clip.dataset.item === focused.item : clip.dataset.cue === focused.cue)?.focus({preventScroll:true});
    }
    document.addEventListener('review-cues-updated', renderTracks);
    document.addEventListener('review-cue-selected', () => {
        for (const clip of tracks.querySelectorAll('.cleanupSubtitleClip')) {
            clip.setAttribute('aria-pressed', String(Number(clip.dataset.cue) === selected));
        }
    });

    function controls() {
        if (closed) return;
        const waiting = pending || !state, noMedia = waiting || !mediaReady();
        const item = current(), selected = selectedItems(), pendingOnly = selected.length && selected.every(i => i.status === 'pending');
        const noRect = !pendingOnly || selected.some(i => !i.rect);
        for (const id of ['cleanupNew', 'cleanupPreview']) $(id).disabled = noMedia;
        let validRange = false;
        if (state) try { times(); validRange = true; } catch { /* Keep the fields editable. */ }
        $('cleanupAdd').disabled = noMedia || !validRange;
        $('cleanupDirectCut').disabled = noMedia || !explicitNew || !validRange || drawing || moving;
        const selectedImage = imageAsset(selectedImageId);
        $('cleanupImageTools').hidden = Boolean(item) || !selectedImage;
        $('cleanupImageHint').textContent = selectedImage ? `Ảnh đã chọn: ${selectedImage.label}. Đặt mốc và vẽ vùng để chèn.` : '';
        $('cleanupAddImage').disabled = noMedia || Boolean(item) || !selectedImage || !validRange || !rect || drawing || moving;
        const locked = noMedia || Boolean(item && !editable(item));
        const conflict = item && (!baseItem || !sameItem(baseItem, item));
        for (const id of ['cleanupDraw', 'cleanupTakeStart', 'cleanupTakeEnd', 'cleanupWhole', 'cleanupStart', 'cleanupEnd']) $(id).disabled = locked;
        $('cleanupKind').disabled = locked || visual(item);
        $('cleanupClearRect').disabled = locked || !rect || visual(item);
        $('cleanupMoveRegion').disabled = locked || !rect;
        $('cleanupEdit').disabled = locked || !item || !!conflict || (visual(item) && !itemDirty());
        $('cleanupEdit').textContent = visual(item) ? 'Lưu hiệu ứng đã duyệt' : 'Lưu chỉnh sửa mục';
        $('cleanupCenter').disabled = $('cleanupZoom').disabled = noMedia;
        for (const handle of handles) handle.disabled = locked;
        paintTimeline();
        $('cleanupScanAll').disabled = $('cleanupScanRange').disabled = noMedia || state?.scan.running;
        $('cleanupStop').disabled = waiting || state?.scan.status !== 'running';
        $('cleanupPrev').disabled = waiting || state?.page === 0;
        $('cleanupNext').disabled = waiting || (state?.page + 1) * 50 >= state?.total;
        const needsSave = marks.has(currentId) && itemDirty();
        $('cleanupApprovalHint').hidden = !needsSave;
        for (const button of approveButtons) {
            const action = button.dataset.action;
            button.disabled = noMedia || !pendingOnly || needsSave || (action !== 'cut' && noRect)
                || (['logo', 'overlay'].includes(action) && !state?.logo);
        }
        for (const option of $('cleanupPreview').options) {
            option.disabled = Boolean(option.value) && (!rect || (['logo', 'overlay'].includes(option.value) && !previewAssetId(option.value)));
        }
        $('cleanupSkip').disabled = noMedia || !pendingOnly;
        $('cleanupReopen').disabled = waiting || !selected.length || selected.some(i => i.status === 'pending');
        $('cleanupImport').disabled = noMedia || state?.scan.running || !state?.previous.length;
        $('cleanupLogo').disabled = $('cleanupMap').disabled = noMedia;
        $('cleanupImageUpload').disabled = waiting;
        imagePicker.disabled = waiting || !imageAssets().length;
        $('cleanupSamples').hidden = noMedia || !item;
        $('cleanupHelp').hidden = !mediaFailed;
        $('cleanupHelp').textContent = mediaFailed ? 'Không thể duyệt bằng chứng hoặc quét từ video không phát được. Dùng dự án tương ứng với MP4 H.264 + AAC. Bạn vẫn có thể sửa văn bản phụ đề.' : '';
    }

    function frameBounds() {
        const box = v.getBoundingClientRect();
        const ratio = Math.min(box.width / v.videoWidth, box.height / v.videoHeight);
        const width = v.videoWidth * ratio, height = v.videoHeight * ratio;
        return {left: box.left + (box.width - width) / 2, top: box.top + (box.height - height) / 2, width, height};
    }

    function previewGeometry() {
        const now = toMs(v.currentTime), action = $('cleanupPreview').value;
        let shape = drag?.rect || drag?.original || rect;
        let inTime = evidenceTime !== null && Math.abs(now - evidenceTime) <= 80;
        try {
            const {start_ms, end_ms} = times();
            const inRange = now >= start_ms && now < end_ms;
            inTime ||= inRange;
            if (baseItem && !drag && baseItem.kind === $('cleanupKind').value && rectKey(rect) === rectKey(baseItem.rect)) {
                // Mirror the saved trim: carry the last position at the new start forward.
                const at = inRange && (!action || action === 'blur') ? now : start_ms;
                for (const position of baseItem.positions) {
                    if (position.at_ms > at) break;
                    shape = position.rect;
                }
            }
        } catch { /* No valid interval to preview. */ }
        return {shape, action, inTime:inTime || moving || drawing};
    }

    function paint() {
        if (closed || !workspaceOpen || !mediaReady()) return;
        const box = frameBounds(), origin = layer.getBoundingClientRect();
        const {shape, action, inTime} = previewGeometry();
        region.hidden = !shape;
        region.classList.toggle('draft', drawing);
        effect.hidden = !(shape && inTime && ['blur', 'cover', 'logo', 'overlay'].includes(action));
        if (shape) {
            for (const element of [region, effect]) {
                Object.assign(element.style, {left: `${box.left - origin.left + box.width * shape.x}px`,
                    top: `${box.top - origin.top + box.height * shape.y}px`,
                    width: `${box.width * shape.w}px`, height: `${box.height * shape.h}px`});
            }
        }
        effect.classList.toggle('blur', action === 'blur' || action === 'logo');
        effect.classList.toggle('cover', action === 'cover');
        const imageId = ['logo', 'overlay'].includes(action) ? previewAssetId(action) : null;
        paintAsset(image, imageId);
    }

    function paintAsset(element, id) {
        element.hidden = !id;
        if (id && element.getAttribute('src') !== assetURL(id)) element.src = assetURL(id);
        if (!id) element.removeAttribute('src');
    }

    function renderImagePicker() {
        const assets = imageAssets();
        if (!imageAsset(selectedImageId)) selectedImageId = assets[0]?.id || '';
        imagePicker.replaceChildren(...(assets.length ? assets.map(({id, label}) => new Option(label, id)) : [new Option('Chưa có ảnh', '')]));
        imagePicker.value = selectedImageId;
        paintAsset($('cleanupImagePreview'), selectedImageId);
    }

    function render() {
        if (closed || !state) return;
        const ids = new Set(state.items.map(i => i.id));
        marks = new Set([...marks].filter(id => ids.has(id)));
        if (currentId && !ids.has(currentId)) clearItem();
        const list = $('cleanupItems'), scroll = list.scrollTop;
        const fragment = document.createDocumentFragment();
        for (const item of state.items) {
            const row = document.createElement('li');
            row.classList.toggle('selected', item.id === currentId);
            const check = Object.assign(document.createElement('input'), {type:'checkbox', checked:marks.has(item.id)});
            check.setAttribute('aria-label', `Chọn ${itemName(item)} ${ms(item.start_ms)}`);
            check.onchange = () => {
                if (check.checked) marks.add(item.id);
                else marks.delete(item.id);
                controls();
            };
            const description = document.createElement('div');
            description.className = 'grow';
            const title = Object.assign(document.createElement('strong'), {textContent:itemName(item)});
            const times = Object.assign(document.createElement('small'), {textContent:`${ms(item.start_ms)} – ${ms(item.end_ms)} · ${statuses[item.status]}${item.action ? ' · ' + actions[item.action] : ''}`});
            const reason = Object.assign(document.createElement('small'), {textContent:item.reason});
            description.append(title, times, reason);
            const open = Object.assign(document.createElement('button'), {textContent:'Xem mục'});
            open.onclick = () => openItem(item);
            row.append(check, description, open);
            fragment.append(row);
        }
        list.replaceChildren(fragment);
        list.scrollTop = scroll;
        const {summary, scan} = state;
        $('cleanupSummary').textContent = `${summary.pending} chờ duyệt · ${summary.approved} đã duyệt · ${summary.skipped} bỏ qua · Cắt hợp nhất ${ms(summary.cut_ms)}`;
        $('cleanupPage').textContent = `Trang ${state.page + 1} / ${Math.max(1, Math.ceil(state.total / 50))} · ${state.total} mục`;
        $('cleanupProgress').textContent = ({idle:'Chưa quét trong phiên này.', running:`Đang quét · ${scan.progress}%`, stopping:'Đang dừng và giữ lô đã hoàn tất…', done:'Lượt quét đã xong. Hãy rà soát các đề xuất.', stopped:'Đã dừng; các mục đã lưu vẫn còn.', error:'Lượt quét không hoàn tất.'})[scan.status];
        $('cleanupWarnings').textContent = scan.warnings.join(' ');
        $('cleanupAssetsStatus').textContent = `Logo: ${state.logo ? 'đã tải' : 'chưa có'} · Mẫu bản đồ: ${state.map_sample ? 'đã tải' : 'chưa có'}`;
        paintAsset($('cleanupAssetPreview'), state.logo);
        renderImagePicker();
        const previous = $('cleanupPrevious');
        const chosen = previous.value;
        previous.replaceChildren(...state.previous.map(({label}) => new Option(label, label)));
        if (state.previous.some(prior => prior.label === chosen)) previous.value = chosen;
        $('cleanupImportRow').hidden = !state.previous.length;
        const item = current();
        $('cleanupItemStatus').textContent = item ? `${itemName(item)} · ${statuses[item.status]}${item.action ? ' · ' + actions[item.action] : ''}` : 'Chưa mở mục. Có thể nhập mốc và thêm mục thủ công.';
        renderTracks();
        controls();
        paint();
    }

    function update(next, force = false) {
        if (!force && state && next.revision === state.revision && next.page === state.page &&
                JSON.stringify(next.scan) === JSON.stringify(state.scan) &&
                JSON.stringify(next.previous) === JSON.stringify(state.previous)) return;
        const incoming = next.items.find(item => item.id === currentId);
        if (baseItem && incoming && !sameItem(baseItem, incoming)) {
            const interrupted = drag || trim || moving || drawing;
            cancelTrim();
            stopDrawing();
            if (itemDirty()) message('Mục đang sửa đã thay đổi. Mở lại mục để lấy bản mới trước khi lưu.', true);
            else {
                fillItem(incoming);
                if (interrupted) message('Mục đã thay đổi ở cửa sổ khác. Đã hủy thao tác kéo.', true);
            }
        }
        state = next;
        render();
    }

    async function refresh(page = state?.page || 0, force = false, resetItem = false) {
        const foreground = force || !state;
        if (pending || closed || (!foreground && backgroundRefresh)) return;
        const ticket = ++refreshId;
        if (foreground) {
            pending = true;
            controls();
        } else {
            backgroundRefresh = true;
        }
        try {
            const r = await fetch(`cleanup/state?page=${page}`);
            const data = await r.json();
            if (!r.ok) throw Error(data.error);
            if (!closed && ticket === refreshId) {
                if (resetItem) clearItem();
                update(data, force);
            }
        } catch (error) {
            if (!closed && ticket === refreshId) message(error.message || 'Không đọc được kế hoạch làm sạch.', true);
        } finally {
            if (foreground) pending = false;
            else backgroundRefresh = false;
            controls();
        }
    }

    async function mutate(request, success, apply) {
        if (pending || closed || !state) return;
        ++refreshId; // A background snapshot must not overwrite a newer mutation.
        pending = true;
        controls();
        message();
        try {
            const next = await request(state.revision, state.page);
            if (closed) return;
            if (apply) apply(next);
            update(next, true);
            message(success);
        } catch (error) {
            if (!closed) message(error.message || 'Không lưu được. Hãy thử lại.', true);
        } finally {
            pending = false;
            controls();
        }
    }

    const command = (op, data = {}, success = '', apply) => mutate(
        (revision, page) => post('cleanup/command', {op, ...data, revision, page}), success, apply);

    function hideEvidence() {
        evidence.hidden = true;
        evidence.removeAttribute('src');
        evidenceTime = null;
    }

    function showSample(index) {
        const item = current();
        if (!item || !mediaReady()) return;
        const sample = item.samples[index];
        pauseAt();
        seek(sample / 1000);
        evidenceTime = sample;
        evidence.hidden = false;
        evidence.src = `cleanup/evidence?ms=${sample}`;
        paint();
    }

    evidence.onerror = () => {
        if (evidence.hasAttribute('src')) {
            evidence.hidden = true;
            message('Không lấy được ảnh tĩnh ở mốc này. Kiểm tra khung video đang hiển thị hoặc thử mẫu khác.', true);
        }
    };

    function fillItem(item, resetPreview = true) {
        currentId = item.id;
        explicitNew = false;
        newRange = null;
        baseItem = item;
        rect = item.rect;
        $('cleanupStart').value = ms(item.start_ms);
        $('cleanupEnd').value = ms(item.end_ms);
        $('cleanupKind').value = item.kind;
        if (resetPreview) $('cleanupPreview').value = visual(item) ? item.action : '';
    }

    function openItem(item, fromTimeline = false) {
        // Clip selection only requires source metadata, even when a prior seek is still decoding.
        const canOpen = fromTimeline ? !mediaFailed && v.readyState >= 1 : mediaReady();
        if (!canOpen || !discardCleanup()) return;
        cancelTrim();
        stopDrawing();
        if (panel.hidden) showTab($('effectsTab'));
        if (fromTimeline) panel.scrollTop = 0;
        fillItem(item);
        center = fromTimeline ? item.start_ms : item.evidence_ms;
        message();
        render();
        if (fromTimeline) {
            hideEvidence();
            pauseAt();
            seek(item.start_ms / 1000);
        } else showSample(1);
    }

    function times() {
        const start_ms = parseMs($('cleanupStart').value), end_ms = parseMs($('cleanupEnd').value);
        if (start_ms >= end_ms || end_ms > state.duration_ms) throw Error('Mốc đầu phải trước mốc cuối và nằm trong video.');
        return {start_ms, end_ms};
    }

    function withTimes(callback) {
        if (!mediaReady() || !state) return;
        try { callback(times()); }
        catch (error) { message(error.message, true); }
    }

    function unionDuration(items) {
        let total = 0, end = 0;
        for (const item of [...items].sort((a,b) => a.start_ms - b.start_ms)) {
            total += Math.max(0, item.end_ms - Math.max(end, item.start_ms));
            end = Math.max(end, item.end_ms);
        }
        return total;
    }

    function approve(action) {
        const selected = selectedItems();
        if (!selected.length) return;
        pauseAt();
        const consequence = action === 'cut' ? '\nVideo, âm thanh và phụ đề sẽ đổi timeline trong bản xuất.' : '';
        if (!window.confirm(`${actions[action]} ${selected.length} mục?\nThời lượng hợp nhất: ${ms(unionDuration(selected))}.${consequence}\nChỉ lưu quyết định; video gốc không đổi.`)) return;
        command('approve', {ids:selected.map(i => i.id), action}, 'Đã duyệt. Quyết định chỉ dùng khi xuất video.', () => marks.clear());
    }

    async function upload(kind, input) {
        const file = input.files[0];
        input.value = '';
        if (!file || !state) return;
        if (file.size > 4 * 1024 * 1024) return message('Ảnh vượt quá 4 MiB. Hãy thu nhỏ ảnh.', true);
        const item = current();
        const discardItem = kind === 'logo' && !item?.image_id && ['logo', 'overlay'].includes(item?.action) && itemDirty();
        if (kind === 'logo' && state.logo) {
            const warning = discardItem ? '\nChỉnh sửa hiệu ứng chưa lưu của mục đang mở sẽ bị bỏ.' : '';
            if (!window.confirm('Thay logo sẽ đưa các mục đã duyệt dùng logo chung về chờ duyệt. Ảnh chèn riêng không thay đổi.' + warning + '\nTiếp tục?')) return;
        }
        await mutate(async (revision, page) => {
            const headers = {'Content-Type':file.type || 'application/octet-stream', 'X-Cleanup-Revision':String(revision)};
            if (kind === 'image') headers['X-Cleanup-Image-Name'] = encodeURIComponent(file.name);
            const result = await fetch(`cleanup/upload/${kind}?page=${page}`, {method:'POST', body:file, headers});
            const data = await result.json();
            if (!result.ok) throw Error(data.error);
            return data;
        }, 'Đã lưu ảnh trong dự án.', next => {
            if (kind === 'image') selectedImageId = next.images.find(asset => !imageAsset(asset.id))?.id || selectedImageId;
            if (discardItem) {
                const incoming = next.items.find(candidate => candidate.id === currentId);
                if (incoming) {
                    cancelTrim();
                    stopDrawing();
                    fillItem(incoming);
                }
            }
        });
    }

    function point(event, inside = false) {
        const box = frameBounds();
        const x = (event.clientX - box.left) / box.width, y = (event.clientY - box.top) / box.height;
        if (inside && (x < 0 || x > 1 || y < 0 || y > 1)) return null;
        return {x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y))};
    }

    function stopDrawing() {
        if (drag && layer.hasPointerCapture(drag.pointer)) layer.releasePointerCapture(drag.pointer);
        drag = null;
        drawing = moving = false;
        layer.classList.remove('drawing', 'moving');
        $('cleanupMoveRegion').setAttribute('aria-pressed', 'false');
        $('cleanupDraw').setAttribute('aria-pressed', 'false');
        $('cleanupDrawHelp').hidden = true;
    }

    layer.onpointerdown = event => {
        if ((!drawing && !moving) || drag || pending || event.button !== 0) return;
        if (moving && event.target !== region) return;
        const start = point(event, true);
        if (!start) return;
        drag = {start, pointer:event.pointerId, original:moving ? previewGeometry().shape : null};
        layer.setPointerCapture(event.pointerId);
        event.preventDefault();
    };
    layer.onpointermove = event => {
        if (!drag || drag.pointer !== event.pointerId) return;
        const p = point(event), s = drag.start;
        if (drag.original) {
            const {x, y, w, h} = drag.original;
            drag.rect = {x:clamp(round(x + p.x - s.x), 0, 1 - w), y:clamp(round(y + p.y - s.y), 0, 1 - h), w, h};
        } else {
            const x = round(Math.min(p.x, s.x)), y = round(Math.min(p.y, s.y));
            drag.rect = {x, y, w:round(round(Math.max(p.x, s.x)) - x), h:round(round(Math.max(p.y, s.y)) - y)};
        }
        paint();
    };
    layer.onpointerup = event => {
        if (!drag || drag.pointer !== event.pointerId) return;
        layer.onpointermove(event);
        if (drag.rect.w && drag.rect.h && (!drag.original || rectKey(drag.rect) !== rectKey(drag.original))) rect = drag.rect;
        stopDrawing();
        controls();
        paint();
    };
    layer.onpointercancel = () => { stopDrawing(); controls(); paint(); };
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && (drawing || moving)) { stopDrawing(); controls(); paint(); }
        if (event.key === 'Escape' && trim) cancelTrim();
    }, true);

    $('cleanupDraw').onclick = () => {
        stopDrawing();
        hideEvidence();
        pauseAt();
        drawing = true;
        layer.classList.add('drawing');
        $('cleanupDraw').setAttribute('aria-pressed', 'true');
        $('cleanupDrawHelp').textContent = 'Kéo giữa hai góc trong khung video · Esc để hủy';
        $('cleanupDrawHelp').hidden = false;
        stage.scrollIntoView({block:'nearest'});
        controls();
        paint();
    };
    $('cleanupMoveRegion').onclick = () => {
        const wasMoving = moving;
        stopDrawing();
        if (wasMoving) { controls(); paint(); return; }
        hideEvidence();
        const now = toMs(pauseAt());
        withTimes(range => { if (now < range.start_ms || now >= range.end_ms) seek(range.start_ms / 1000); });
        moving = true;
        layer.classList.add('moving');
        $('cleanupMoveRegion').setAttribute('aria-pressed', 'true');
        $('cleanupDrawHelp').textContent = 'Kéo vùng đã vẽ đến vị trí mới · Esc để hủy';
        $('cleanupDrawHelp').hidden = false;
        stage.scrollIntoView({block:'nearest'});
        controls();
        paint();
    };
    $('cleanupClearRect').onclick = () => { stopDrawing(); rect = null; controls(); paint(); };
    $('cleanupTakeStart').onclick = () => { $('cleanupStart').value = stamp(pauseAt()); controls(); };
    $('cleanupTakeEnd').onclick = () => { $('cleanupEnd').value = stamp(pauseAt()); controls(); };
    $('cleanupStart').oninput = $('cleanupEnd').oninput = $('cleanupKind').onchange = () => { controls(); paint(); };
    $('cleanupZoom').onchange = $('cleanupCenter').onclick = () => {
        center = toMs(v.currentTime);
        renderTracks();
        paintTimeline();
    };
    function clearItem() {
        cancelTrim();
        stopDrawing();
        hideEvidence();
        currentId = baseItem = rect = newRange = null;
        explicitNew = false;
        $('cleanupKind').value = 'content';
        $('cleanupPreview').value = '';
        $('cleanupStart').value = $('cleanupEnd').value = '';
    }
    $('cleanupNew').onclick = () => {
        if (!discardCleanup()) return;
        clearItem();
        explicitNew = true;
        showTab($('effectsTab'));
        panel.scrollTop = 0;
        const start = clamp(toMs(pauseAt()), 0, state.duration_ms - 1);
        center = start;
        setRange(start, Math.min(start + 2000, state.duration_ms));
        render();
    };
    $('cleanupWhole').onclick = () => setRange(0, state.duration_ms);
    $('cleanupDirectCut').onclick = () => withTimes(range => {
        if ($('cleanupDirectCut').disabled) return;
        pauseAt();
        if (!window.confirm(`Cắt bỏ ${ms(range.start_ms)} – ${ms(range.end_ms)} khi xuất MP4?\nHình, tiếng và phụ đề sẽ được căn lại. Video nguồn không đổi.`)) return;
        command('add_cut', range, 'Đã lưu khoảng cắt. Thay đổi có hiệu lực khi xuất MP4.', next => {
            fillItem(next.items.at(-1));
            hideEvidence();
        });
    });
    ruler.onclick = event => {
        if (!state || !mediaReady()) return;
        const box = ruler.getBoundingClientRect(), view = viewport();
        hideEvidence();
        pauseAt();
        seek((view.start + view.span * clamp((event.clientX - box.left - ruler.clientLeft) / ruler.clientWidth, 0, 1)) / 1000);
    };
    ruler.onkeydown = event => {
        if (!state || !mediaReady() || !['ArrowLeft','ArrowRight'].includes(event.key)) return;
        event.preventDefault();
        hideEvidence();
        nudge(event.key === 'ArrowLeft' ? -.1 : .1);
    };
    function adjustBound(index, value, range) {
        if (index) setRange(range.start_ms, clamp(value, range.start_ms + 1, state.duration_ms));
        else setRange(clamp(value, 0, range.end_ms - 1), range.end_ms);
    }
    function cancelTrim() {
        if (!trim) return;
        const {handle, pointer, range} = trim;
        trim = null;
        if (handle.hasPointerCapture(pointer)) handle.releasePointerCapture(pointer);
        setRange(range.start_ms, range.end_ms);
    }
    for (const [index, handle] of handles.entries()) {
        const bound = range => index ? range.end_ms : range.start_ms;
        handle.onpointerdown = event => {
            if (event.button !== 0 || trim || handle.disabled) return;
            withTimes(range => {
                stopDrawing();
                hideEvidence();
                pauseAt();
                trim = {range, handle, pointer:event.pointerId, x:event.clientX, view:viewport(), width:trimLane.clientWidth};
                handle.setPointerCapture(event.pointerId);
                event.preventDefault();
            });
        };
        handle.onpointermove = event => {
            if (!trim || trim.handle !== handle || trim.pointer !== event.pointerId) return;
            const delta = (event.clientX - trim.x) * trim.view.span / trim.width;
            adjustBound(index, bound(trim.range) + Math.round(delta), trim.range);
        };
        handle.onpointerup = event => {
            if (!trim || trim.handle !== handle || trim.pointer !== event.pointerId) return;
            handle.onpointermove(event);
            trim = null;
        };
        handle.onpointercancel = handle.onlostpointercapture = cancelTrim;
        handle.onkeydown = event => {
            if (!['ArrowLeft','ArrowRight'].includes(event.key) || handle.disabled) return;
            event.preventDefault();
            hideEvidence();
            pauseAt();
            withTimes(range => adjustBound(index, bound(range) + (event.key === 'ArrowRight' ? 100 : -100), range));
        };
    }
    $('cleanupBrowse').onclick = () => {
        $('cleanupScanFields').scrollIntoView({block:'start'});
        $('cleanupScanAll').focus({preventScroll:true});
    };
    $('cleanupScanAll').onclick = () => command('scan_start');
    $('cleanupScanRange').onclick = () => withTimes(range => command('scan_start', range));
    $('cleanupStop').onclick = () => command('scan_stop');
    function changePage(step) {
        if (!discardCleanup()) return;
        refresh(state.page + step, true, true);
    }
    $('cleanupPrev').onclick = () => changePage(-1);
    $('cleanupNext').onclick = () => changePage(1);
    $('cleanupBefore').onclick = () => showSample(0);
    $('cleanupAt').onclick = () => showSample(1);
    $('cleanupAfter').onclick = () => showSample(2);
    $('cleanupPreview').onchange = paint;
    $('cleanupAdd').onclick = () => withTimes(range => command('add', {...range, rect, kind:$('cleanupKind').value,
        evidence_ms:toMs(v.currentTime)}, 'Đã thêm mục chờ duyệt.', next => {
            fillItem(next.items.at(-1), false);
            hideEvidence();
        }));
    $('cleanupAddImage').onclick = () => withTimes(range => {
        if ($('cleanupAddImage').disabled) return;
        const evidence_ms = toMs(pauseAt());
        command('add_image', {...range, rect, image_id:selectedImageId, evidence_ms}, 'Đã chèn ảnh vào timeline.', next => {
            fillItem(next.items.at(-1));
            hideEvidence();
            seek(clamp(evidence_ms, range.start_ms, range.end_ms - 1) / 1000);
        });
    });
    $('cleanupEdit').onclick = () => withTimes(range => {
        const item = current();
        if (!editable(item) || !sameItem(baseItem, item)) return;
        const approved = visual(item);
        if (approved && !window.confirm(`Lưu phạm vi ${ms(range.start_ms)} – ${ms(range.end_ms)} và vị trí cho hiệu ứng đã duyệt? Bản xuất sau sẽ dùng thay đổi này.`)) return;
        command(approved ? 'edit_visual' : 'edit', {...range, rect, kind:$('cleanupKind').value, id:currentId},
            approved ? 'Đã lưu hiệu ứng. Mục vẫn được duyệt.' : 'Đã lưu mốc và vùng của mục chờ duyệt.', next => {
                fillItem(next.items.find(item => item.id === currentId), false);
                hideEvidence();
            });
    });
    for (const button of approveButtons) button.onclick = () => approve(button.dataset.action);
    $('cleanupSkip').onclick = () => command('skip', {ids:[...marks]}, 'Đã bỏ qua mục.', () => marks.clear());
    $('cleanupReopen').onclick = () => {
        const selected = selectedItems();
        const detachCurrent = selected.some(item => item.id === currentId && item.image_id);
        if (selected.some(item => item.image_id) && !window.confirm('Đưa về chờ duyệt sẽ gỡ ảnh chèn riêng khỏi hiệu ứng này và bỏ chỉnh sửa chưa lưu của mục đó. Ảnh vẫn còn trong Tài nguyên. Tiếp tục?')) return;
        command('reopen', {ids:[...marks]}, 'Đã đưa mục về chờ duyệt.', next => {
            marks.clear();
            if (detachCurrent) {
                cancelTrim();
                stopDrawing();
                fillItem(next.items.find(item => item.id === currentId));
                hideEvidence();
            }
        });
    };
    $('cleanupLogo').onchange = event => upload('logo', event.target);
    $('cleanupMap').onchange = event => upload('map_sample', event.target);
    $('cleanupImageUpload').onchange = event => upload('image', event.target);
    imagePicker.onchange = () => {
        selectedImageId = imagePicker.value;
        paintAsset($('cleanupImagePreview'), selectedImageId);
        controls();
    };
    $('cleanupImport').onclick = () => {
        const prior = state?.previous.find(choice => choice.label === $('cleanupPrevious').value);
        if (prior && window.confirm(`Nhập ${prior.approved} mục đã duyệt và ảnh từ bản dịch này?\nCắt hợp nhất: ${ms(prior.cut_ms)}. Hãy rà soát lại trước khi xuất.`)) {
            command('import', {previous:prior.label, previous_revision:prior.revision}, 'Đã nhập các mục đã duyệt.');
        }
    };

    const resize = new ResizeObserver(() => {
        if (!workspaceOpen || closed) return;
        paintTimeline();
        if (Math.max(8, ruler.getBoundingClientRect().width) !== trackWidth) renderTracks();
        paint();
    });
    resize.observe(stage);
    resize.observe(tracks);
    resize.observe(ruler);
    for (const event of ['loadeddata', 'seeked', 'timeupdate']) v.addEventListener(event, () => { controls(); paint(); });
    v.addEventListener('error', () => {
        if (closed) return;
        mediaFailed = true;
        hideEvidence();
        stopDrawing();
        layer.hidden = true;
        controls();
    });
    toggle.hidden = false;
    let previewOpen = false;
    toggle.onclick = () => {
        if (closed) return;
        workspaceOpen = !workspaceOpen;
        workspace.classList.toggle('cleanup-workspace', workspaceOpen);
        for (const id of workspaceVisible) $(id).hidden = !workspaceOpen;
        toggle.setAttribute('aria-expanded', String(workspaceOpen));
        layer.hidden = !workspaceOpen || mediaFailed;
        const previewOptions = $('previewOptions');
        if (!workspaceOpen) {
            previewOpen = previewOptions.open;
            previewOptions.open = true;
            cancelTrim();
            stopDrawing();
            clearInterval(polling);
            panel.hidden = $('cleanupAssets').hidden = true;
            subtitlePanel.hidden = false;
            subtitlePanel.removeAttribute('role');
            subtitlePanel.removeAttribute('aria-labelledby');
            return;
        }
        previewOptions.open = previewOpen;
        subtitlePanel.setAttribute('role', 'tabpanel');
        subtitlePanel.setAttribute('aria-labelledby', 'subtitlesTab');
        showTab($('effectsTab'));
        if (!currentId && !itemDirty() && !$('cleanupStart').value && !$('cleanupEnd').value && mediaReady()) {
            newRange = {start:stamp(v.currentTime), end:stamp(Math.min(v.currentTime + 2, v.duration))};
            $('cleanupStart').value = newRange.start;
            $('cleanupEnd').value = newRange.end;
        }
        if (state) render();
        controls();
        refresh(state?.page || 0, true);
        polling = setInterval(() => refresh(), 1000);
    };
    const finish = new MutationObserver(() => {
        if (!closed) return;
        clearInterval(polling);
        resize.disconnect();
        finish.disconnect();
        toggle.hidden = true;
    });
    finish.observe(document.querySelector('main'), {childList:true});
})();

/* ثبت نسخه (مودال مشترک بین همه‌ی صفحه‌ها) */
function openPrescriptionModal() {
    var m = document.getElementById('prescriptionModal');
    if (!m) { location.href = '/dashboard/?action=prescription'; return; }
    document.body.classList.remove('drawer-open');
    m.style.display = 'flex';
    document.getElementById('trackingCode').focus();
}
function closePrescriptionModal() {
    document.getElementById('prescriptionModal').style.display = 'none';
    document.getElementById('trackingCode').value = '';
    document.getElementById('nationalId').value = '';
    document.getElementById('insuranceType').value = 'tamin';
    document.getElementById('prescriptionMsg').innerHTML = '';
}
function submitPrescription() {
    var modal = document.getElementById('prescriptionModal');
    var tracking = document.getElementById('trackingCode').value.trim();
    var national = document.getElementById('nationalId').value.trim();
    var msgDiv = document.getElementById('prescriptionMsg');
    var btn = document.getElementById('rxSubmit');
    if (!tracking || !national) {
        msgDiv.innerHTML = '<div class="alert alert-danger">لطفاً تمام فیلدها را پر کنید.</div>';
        return;
    }
    var formData = new FormData();
    formData.append('tracking_code', tracking);
    formData.append('national_id', national);
    formData.append('insurance_type', document.getElementById('insuranceType').value);
    formData.append('csrfmiddlewaretoken', csrfToken());
    btn.disabled = true;
    fetch(modal.dataset.submitUrl, { method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': csrfToken()}, body: formData })
    .then(function (r) { return r.json(); })
    .then(function (data) {
        if (data.success) {
            msgDiv.innerHTML = '<div class="alert alert-success"><i class="fas fa-circle-check"></i> ' + esc(data.message) + '</div>';
            setTimeout(function () { closePrescriptionModal(); if (window.loadNotifications) loadNotifications(); }, 1800);
        } else {
            msgDiv.innerHTML = '<div class="alert alert-danger"><i class="fas fa-circle-xmark"></i> ' + esc(data.error) + '</div>';
        }
    })
    .catch(function () { msgDiv.innerHTML = '<div class="alert alert-danger">ارتباط با سرور برقرار نشد. اینترنت خود را بررسی کنید.</div>'; })
    .finally(function () { btn.disabled = false; });
}
document.addEventListener('DOMContentLoaded', function () {
    if (new URLSearchParams(location.search).get('action') === 'prescription') openPrescriptionModal();
});

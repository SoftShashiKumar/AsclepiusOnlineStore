import React, { useState, useEffect, useRef, useContext } from 'react';
import axios from 'axios';
import { baseURL, getCurrentFirmId } from '../apiConfig';
import { FirmProfileContext } from '../context/FirmProfileContext';
import './SalesVoucher.css';

function UnholdSales() {
  const { firmProfile } = useContext(FirmProfileContext);

  const getTodayLocal = () => {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };

  const formatDisplayDate = (isoDate) => {
    if (!isoDate || !isoDate.includes('-')) return isoDate || '';
    const [y, m, d] = isoDate.split('-');
    return `${d}-${m}-${y}`;
  };

  const [holdBills, setHoldBills] = useState([]);
  const [customersList, setCustomersList] = useState([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [selectedBill, setSelectedBill] = useState(null);
  const [unholdDate, setUnholdDate] = useState(getTodayLocal);

  // SP Calculation states (same workflow as SalesVoucher)
  const [selectedActionTypes, setSelectedActionTypes] = useState([]);
  const [activationSubAction, setActivationSubAction] = useState('');
  const [repurchaseSubAction, setRepurchaseSubAction] = useState('');
  const [forId, setForId] = useState('');
  const [forName, setForName] = useState('');
  const [useSP, setUseSP] = useState('');
  const [actionRemarks, setActionRemarks] = useState('');
  const [customerActionsList, setCustomerActionsList] = useState([]);

  const [activeDropdown, setActiveDropdown] = useState(null);
  const spForIdRef = useRef(null);
  const spForNameRef = useRef(null);

  const activeFirm = (firmProfile?.firm_id || getCurrentFirmId() || 'SHREE').toUpperCase();

  const fetchHoldBills = async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${baseURL}/api/unhold-sales/?firm_id=${activeFirm}`, {
        headers: { 'X-Firm-ID': activeFirm },
      });
      if (res.data && res.data.status === 'success') {
        setHoldBills(res.data.data || []);
      } else {
        setHoldBills([]);
      }
    } catch (err) {
      console.error('Error fetching hold sales:', err);
      alert('Hold bills load karne me dikkat aayi!');
    } finally {
      setLoading(false);
    }
  };

  const fetchCustomers = async () => {
    try {
      const res = await axios.get(`${baseURL}/api/get_customers/?firm_id=${activeFirm}`, {
        headers: { 'X-Firm-ID': activeFirm },
      });
      if (res.data && res.data.success && Array.isArray(res.data.customers)) {
        setCustomersList(res.data.customers);
      }
    } catch (err) {
      console.error('Error fetching customers:', err);
    }
  };

  useEffect(() => {
    fetchHoldBills();
    fetchCustomers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeFirm]);

  useEffect(() => {
    const handleClickOutside = (e) => {
      const inId = spForIdRef.current && spForIdRef.current.contains(e.target);
      const inName = spForNameRef.current && spForNameRef.current.contains(e.target);
      if (!inId && !inName) {
        setActiveDropdown(null);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const holdSP = selectedBill ? Math.round((parseFloat(selectedBill.hold_sp) || 0) * 100) / 100 : 0;
  const distributedSP = customerActionsList.reduce((acc, curr) => acc + (parseFloat(curr.useSP) || 0), 0);
  const remainingSP = Math.max(0, Math.round((holdSP - distributedSP) * 100) / 100);

  useEffect(() => {
    if (!selectedBill) {
      setUseSP('');
      return;
    }
    setUseSP(remainingSP >= 0 ? remainingSP.toString() : '0');
  }, [selectedBill, remainingSP]);

  const resetSpForm = () => {
    setSelectedActionTypes([]);
    setActivationSubAction('');
    setRepurchaseSubAction('');
    setForId('');
    setForName('');
    setUseSP('');
    setActionRemarks('');
    setCustomerActionsList([]);
  };

  const handleSelectBill = (bill) => {
    setSelectedBill(bill);
    setSelectedActionTypes([]);
    setActivationSubAction('');
    setRepurchaseSubAction('');
    setActionRemarks('');
    setCustomerActionsList([]);
    setForId(bill.asclepius_id || '');
    setForName(bill.customer || '');
    setUnholdDate(getTodayLocal());
  };

  const ACTION_TYPE_ORDER = ['Bill Approved', 'Activation', 'Repurchase'];

  const handleActionTypeToggle = (type) => {
    setSelectedActionTypes((prev) => {
      const exists = prev.includes(type);
      const next = exists ? prev.filter((t) => t !== type) : [...prev, type];
      if (exists) {
        if (type === 'Activation') setActivationSubAction('');
        if (type === 'Repurchase') setRepurchaseSubAction('');
      }
      return ACTION_TYPE_ORDER.filter((t) => next.includes(t));
    });
  };

  const handleAddCustomerAction = () => {
    if (!selectedBill) return;
    if (selectedActionTypes.length === 0) {
      alert('Please select Bill Approved, Activation, or Repurchase.');
      return;
    }
    if (selectedActionTypes.includes('Activation') && !activationSubAction) {
      alert('Please select 27, 52, or 100 for Activation.');
      return;
    }
    if (selectedActionTypes.includes('Repurchase') && !repurchaseSubAction) {
      alert('Please select SAO or SGO for Repurchase.');
      return;
    }

    const val = parseFloat(useSP) || 0;
    if (val <= 0 && holdSP > 0) {
      alert('Use SP cannot be zero.');
      return;
    }
    if (val > remainingSP + 0.001) {
      alert('Use SP cannot be greater than Remaining SP.');
      return;
    }

    const hasActivation = selectedActionTypes.includes('Activation');
    const hasRepurchase = selectedActionTypes.includes('Repurchase');
    const subParts = [];
    if (hasActivation && activationSubAction) subParts.push(activationSubAction);
    if (hasRepurchase && repurchaseSubAction) subParts.push(repurchaseSubAction);

    const newAction = {
      types: selectedActionTypes,
      type: selectedActionTypes.join(', '),
      subType: subParts.join(', '),
      activationSubType: hasActivation ? activationSubAction : '',
      repurchaseSubType: hasRepurchase ? repurchaseSubAction : '',
      forId: forId,
      forName: forName,
      useSP: val,
      remarks: actionRemarks,
    };

    setCustomerActionsList([...customerActionsList, newAction]);
    setSelectedActionTypes([]);
    setActivationSubAction('');
    setRepurchaseSubAction('');
    setActionRemarks('');
    setForName('');
  };

  const handleSubmitUnhold = async () => {
    if (!selectedBill) return;
    if (customerActionsList.length === 0 || remainingSP > 0.01) {
      alert('Kripya poora Hold SP distribute karke Add karein!');
      return;
    }

    setSubmitting(true);
    try {
      const res = await axios.post(
        `${baseURL}/api/unhold-sales/submit/?firm_id=${activeFirm}`,
        {
          inv_no: selectedBill.inv_no,
          settlement_id: selectedBill.settlement_id,
          unhold_date: unholdDate,
          customerActions: customerActionsList,
        },
        { headers: { 'X-Firm-ID': activeFirm } }
      );

      if (res.data && res.data.status === 'success') {
        alert(res.data.message || 'Bill successfully unhold ho gaya!');
        setHoldBills((prev) => prev.filter((b) => String(b.inv_no) !== String(selectedBill.inv_no)));
        setSelectedBill(null);
        resetSpForm();
      } else {
        alert(res.data?.message || 'Unhold submit nahi ho paya!');
      }
    } catch (err) {
      const msg = err?.response?.data?.message || 'Unhold submit karne me error aaya!';
      alert(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const filteredBills = holdBills.filter((b) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.trim().toLowerCase();
    return (
      String(b.inv_no || '').toLowerCase().includes(q) ||
      String(b.customer || '').toLowerCase().includes(q) ||
      String(b.asclepius_id || '').toLowerCase().includes(q) ||
      String(b.mobile || '').toLowerCase().includes(q)
    );
  });

  const filteredSpForId = customersList.filter((c) => {
    if (!forId.trim()) return true;
    const q = forId.trim().toLowerCase();
    return (c.ds_id || '').toLowerCase().includes(q) || (c.name || '').toLowerCase().includes(q);
  });

  const filteredSpForName = customersList.filter((c) => {
    if (!forName.trim()) return true;
    const q = forName.trim().toLowerCase();
    return (c.name || '').toLowerCase().includes(q) || (c.ds_id || '').toLowerCase().includes(q);
  });

  const unholdRemarkPreview = `Unhold on ${formatDisplayDate(unholdDate)}`;

  return (
    <div className="sales-voucher-container" style={{ padding: '20px', color: '#fff', minHeight: '100vh' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', borderBottom: '1px solid #333', paddingBottom: '12px', marginBottom: '20px' }}>
        <h2 style={{ color: '#d4af37', margin: 0 }}>
          Unhold Sales
          <span style={{ fontSize: '14px', color: '#f39c12', marginLeft: '12px', fontWeight: 'normal' }}>
            ({holdBills.length} Hold Bill{holdBills.length === 1 ? '' : 's'})
          </span>
        </h2>

        <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            type="text"
            className="uniform-input"
            placeholder="Search Inv No, Customer, DS Code..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            style={{ width: '240px', height: '34px' }}
          />
          <button
            type="button"
            onClick={fetchHoldBills}
            style={{ padding: '0 16px', height: '34px', backgroundColor: '#333', color: '#fff', border: '1px solid #555', borderRadius: '4px', cursor: 'pointer' }}
          >
            Refresh
          </button>
        </div>
      </div>

      {/* Hold Bills List */}
      <div className="voucher-section" style={{ marginBottom: '20px' }}>
        <div className="section-label">Hold Sales Bills</div>
        <div style={{ overflowX: 'auto', maxHeight: '260px', overflowY: 'auto' }}>
          <table className="items-table" style={{ width: '100%', fontSize: '13px' }}>
            <thead>
              <tr>
                <th>Inv No</th>
                <th>Bill Date</th>
                <th>Customer</th>
                <th>DS Code</th>
                <th>Mobile</th>
                <th>Pay Mode</th>
                <th>Grand Total</th>
                <th>Hold SP</th>
                <th style={{ textAlign: 'center', width: '110px' }}>Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan="9" style={{ textAlign: 'center', padding: '18px', color: '#aaa' }}>Loading Hold bills...</td>
                </tr>
              ) : filteredBills.length === 0 ? (
                <tr>
                  <td colSpan="9" style={{ textAlign: 'center', padding: '18px', color: '#aaa' }}>Koi Hold bill pending nahi hai.</td>
                </tr>
              ) : (
                filteredBills.map((b) => {
                  const isSelected = selectedBill && String(selectedBill.inv_no) === String(b.inv_no);
                  return (
                    <tr
                      key={b.inv_no}
                      onClick={() => handleSelectBill(b)}
                      style={{
                        cursor: 'pointer',
                        backgroundColor: isSelected ? 'rgba(212, 175, 55, 0.16)' : undefined,
                      }}
                    >
                      <td style={{ fontWeight: 'bold', color: '#bfa15f' }}>#{b.inv_no}</td>
                      <td>{b.bill_date || '-'}</td>
                      <td>{b.customer}</td>
                      <td>{b.asclepius_id || '-'}</td>
                      <td>{b.mobile || '-'}</td>
                      <td>{b.payment_mode || '-'}</td>
                      <td>₹{(b.grand_total || 0).toLocaleString('en-IN')}</td>
                      <td style={{ color: '#f39c12', fontWeight: 'bold' }}>{parseFloat(b.hold_sp || 0).toFixed(2)}</td>
                      <td style={{ textAlign: 'center' }}>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelectBill(b);
                          }}
                          style={{
                            padding: '4px 12px',
                            borderRadius: '4px',
                            border: 'none',
                            fontWeight: 'bold',
                            cursor: 'pointer',
                            backgroundColor: isSelected ? '#2ecc71' : '#bfa15f',
                            color: '#000',
                          }}
                        >
                          {isSelected ? 'Selected' : 'Unhold'}
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Selected Bill Summary + SP Calculation */}
      {selectedBill && (
        <>
          <div className="voucher-section" style={{ marginBottom: '20px' }}>
            <div className="section-label">Selected Bill Details (Read-Only)</div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '15px', marginBottom: '12px' }}>
              <div style={{ display: 'flex', gap: '20px', flexWrap: 'wrap', fontSize: '13.5px' }}>
                <span><strong>Invoice:</strong> <span style={{ color: '#bfa15f' }}>#{selectedBill.inv_no}</span></span>
                <span><strong>Bill Date:</strong> {selectedBill.bill_date || '-'}</span>
                <span><strong>Customer:</strong> {selectedBill.customer}</span>
                <span><strong>DS Code:</strong> {selectedBill.asclepius_id || '-'}</span>
                <span><strong>Mode:</strong> {selectedBill.payment_mode || '-'}</span>
                <span><strong>Grand Total:</strong> <span style={{ color: '#2ecc71', fontWeight: 'bold' }}>₹{(selectedBill.grand_total || 0).toLocaleString('en-IN')}</span></span>
                <span><strong>Hold SP:</strong> <span style={{ color: '#f39c12', fontWeight: 'bold' }}>{holdSP.toFixed(2)}</span></span>
                {selectedBill.adjusted_sp > 0 && (
                  <span style={{ color: '#2ecc71' }}>
                    <strong>(Already Adv. SP Adj:</strong> {parseFloat(selectedBill.adjusted_sp).toFixed(2)})
                  </span>
                )}
              </div>

              <a
                href={`${baseURL}/api/sales/view-pdf/${selectedBill.inv_no}/?firm_id=${activeFirm}`}
                target="_blank"
                rel="noopener noreferrer"
                style={{
                  padding: '5px 12px',
                  backgroundColor: '#00acc1',
                  color: '#fff',
                  borderRadius: '4px',
                  textDecoration: 'none',
                  fontSize: '12.5px',
                  fontWeight: 'bold',
                }}
              >
                View Bill PDF
              </a>
            </div>

            {selectedBill.items && selectedBill.items.length > 0 && (
              <div style={{ overflowX: 'auto' }}>
                <table className="items-table" style={{ width: '100%', fontSize: '12.5px' }}>
                  <thead>
                    <tr>
                      <th>Sl</th>
                      <th>Group</th>
                      <th>Item Name</th>
                      <th>SP</th>
                      <th>Qty</th>
                      <th>Rate</th>
                      <th>Total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedBill.items.map((it, idx) => (
                      <tr key={idx}>
                        <td>{idx + 1}</td>
                        <td>{it.item_group || '-'}</td>
                        <td>{it.item_name}</td>
                        <td>{parseFloat(it.sp || 0).toFixed(2)}</td>
                        <td>{it.quantity}</td>
                        <td>₹{it.rate}</td>
                        <td>₹{it.total}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* SP Calculation Box */}
          <div className="voucher-section sp-calculation-section">
            <div className="section-label">SP Calculation (Unhold &amp; Post to Adjust SP)</div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap', marginBottom: '15px', paddingBottom: '10px', borderBottom: '1px solid #333' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <label style={{ fontSize: '12.5px', fontWeight: 'bold', color: '#bfa15f', margin: 0, textTransform: 'uppercase' }}>
                  Unhold Date:
                </label>
                <input
                  type="date"
                  className="uniform-input"
                  value={unholdDate}
                  onChange={(e) => setUnholdDate(e.target.value)}
                  style={{ width: '150px', height: '32px' }}
                />
              </div>

              <span style={{ fontSize: '12.5px', color: '#00acc1', fontWeight: 'bold', backgroundColor: '#1a1a1a', padding: '4px 10px', borderRadius: '4px', border: '1px solid #00acc1' }}>
                Remark on Adjust SP: {unholdRemarkPreview}
              </span>

              <span style={{ fontSize: '12.5px', color: '#f39c12', fontWeight: 'bold', marginLeft: 'auto' }}>
                Hold SP to Assign: {holdSP.toFixed(2)} | Remaining: {remainingSP.toFixed(2)}
              </span>
            </div>

            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '20px', flexWrap: 'wrap' }}>
              {/* Action Type Checkboxes */}
              <div style={{ display: 'flex', gap: '15px', alignItems: 'center', minHeight: '34px', flexWrap: 'wrap' }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer', whiteSpace: 'nowrap' }}>
                  <input
                    type="checkbox"
                    value="Bill Approved"
                    checked={selectedActionTypes.includes('Bill Approved')}
                    onChange={() => handleActionTypeToggle('Bill Approved')}
                    style={{ accentColor: '#bfa15f', width: '16px', height: '16px' }}
                  />
                  Bill Approved
                </label>

                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer', whiteSpace: 'nowrap' }}>
                    <input
                      type="checkbox"
                      value="Activation"
                      checked={selectedActionTypes.includes('Activation')}
                      onChange={() => handleActionTypeToggle('Activation')}
                      style={{ accentColor: '#bfa15f', width: '16px', height: '16px' }}
                    />
                    Activation
                  </label>
                  {selectedActionTypes.includes('Activation') && (
                    <div style={{ display: 'flex', flexDirection: 'row', gap: '8px', padding: '3px 8px', backgroundColor: '#1a1a1a', border: '1px solid #555', borderRadius: '4px' }}>
                      {['27', '52', '100'].map((sub) => (
                        <label key={sub} style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: 'pointer', whiteSpace: 'nowrap', fontSize: '12px' }}>
                          <input
                            type="radio"
                            name="unholdActSub"
                            value={sub}
                            checked={activationSubAction === sub}
                            onChange={(e) => setActivationSubAction(e.target.value)}
                            style={{ accentColor: '#00acc1', width: '14px', height: '14px' }}
                          />
                          {sub}
                        </label>
                      ))}
                    </div>
                  )}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer', whiteSpace: 'nowrap' }}>
                    <input
                      type="checkbox"
                      value="Repurchase"
                      checked={selectedActionTypes.includes('Repurchase')}
                      onChange={() => handleActionTypeToggle('Repurchase')}
                      style={{ accentColor: '#bfa15f', width: '16px', height: '16px' }}
                    />
                    Repurchase
                  </label>
                  {selectedActionTypes.includes('Repurchase') && (
                    <div style={{ display: 'flex', flexDirection: 'row', gap: '8px', padding: '3px 8px', backgroundColor: '#1a1a1a', border: '1px solid #555', borderRadius: '4px' }}>
                      {['SAO', 'SGO'].map((sub) => (
                        <label key={sub} style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: 'pointer', whiteSpace: 'nowrap', fontSize: '12px' }}>
                          <input
                            type="radio"
                            name="unholdRepSub"
                            value={sub}
                            checked={repurchaseSubAction === sub}
                            onChange={(e) => setRepurchaseSubAction(e.target.value)}
                            style={{ accentColor: '#00acc1', width: '14px', height: '14px' }}
                          />
                          {sub}
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* For ID, For Name, Use SP, Remain SP, Remarks, Add */}
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: '10px', flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px', position: 'relative' }} ref={spForIdRef}>
                  <label style={{ fontSize: '11px', color: '#bfa15f', textTransform: 'uppercase', margin: 0, fontWeight: 'bold' }}>For ID</label>
                  <div className="sales-combobox-wrapper">
                    <input
                      type="text"
                      className="uniform-input"
                      value={forId}
                      autoComplete="off"
                      onFocus={() => setActiveDropdown('sp_for_id')}
                      onChange={(e) => {
                        const val = e.target.value;
                        setForId(val);
                        setActiveDropdown('sp_for_id');
                        const q = val.trim().toLowerCase();
                        if (q) {
                          const match = customersList.find((c) => (c.ds_id || '').toLowerCase() === q);
                          if (match) setForName(match.name || '');
                        }
                      }}
                      style={{ width: '130px', height: '32px' }}
                      placeholder="Search / For ID"
                    />
                    {activeDropdown === 'sp_for_id' && (
                      <ul className="sales-dropdown-list" style={{ minWidth: '220px' }}>
                        {filteredSpForId.length > 0 ? (
                          filteredSpForId.slice(0, 30).map((c) => (
                            <li
                              key={c.id}
                              className="sales-dropdown-item"
                              onMouseDown={() => {
                                setForId(c.ds_id || '');
                                setForName(c.name || '');
                                setActiveDropdown(null);
                              }}
                            >
                              <span className="sales-drop-code">{c.ds_id || '(No ID)'}</span>
                              <span className="sales-drop-sub">{c.name}</span>
                            </li>
                          ))
                        ) : (
                          <li className="sales-dropdown-empty">No matching customer found</li>
                        )}
                      </ul>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px', position: 'relative' }} ref={spForNameRef}>
                  <label style={{ fontSize: '11px', color: '#bfa15f', textTransform: 'uppercase', margin: 0, fontWeight: 'bold' }}>For Name</label>
                  <div className="sales-combobox-wrapper">
                    <input
                      type="text"
                      className="uniform-input"
                      value={forName}
                      autoComplete="off"
                      onFocus={() => setActiveDropdown('sp_for_name')}
                      onChange={(e) => {
                        const val = e.target.value;
                        setForName(val);
                        setActiveDropdown('sp_for_name');
                        const q = val.trim().toLowerCase();
                        if (q) {
                          const match = customersList.find((c) => (c.name || '').toLowerCase() === q);
                          if (match && match.ds_id) setForId(match.ds_id);
                        }
                      }}
                      style={{ width: '150px', height: '32px' }}
                      placeholder="Search / For Name"
                    />
                    {activeDropdown === 'sp_for_name' && (
                      <ul className="sales-dropdown-list" style={{ minWidth: '220px' }}>
                        {filteredSpForName.length > 0 ? (
                          filteredSpForName.slice(0, 30).map((c) => (
                            <li
                              key={c.id}
                              className="sales-dropdown-item"
                              onMouseDown={() => {
                                setForName(c.name || '');
                                setForId(c.ds_id || '');
                                setActiveDropdown(null);
                              }}
                            >
                              <span className="sales-drop-code">{c.name}</span>
                              <span className="sales-drop-sub">DS: {c.ds_id || '-'}</span>
                            </li>
                          ))
                        ) : (
                          <li className="sales-dropdown-empty">No matching customer found</li>
                        )}
                      </ul>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                  <label style={{ fontSize: '11px', color: '#bfa15f', textTransform: 'uppercase', margin: 0, fontWeight: 'bold' }}>Use SP</label>
                  <input
                    type="number"
                    step="0.01"
                    className="uniform-input"
                    value={useSP}
                    onChange={(e) => setUseSP(e.target.value)}
                    style={{ width: '75px', height: '32px' }}
                  />
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                  <label style={{ fontSize: '11px', color: '#bfa15f', textTransform: 'uppercase', margin: 0, fontWeight: 'bold' }}>Remain SP</label>
                  <input
                    type="text"
                    readOnly
                    className="uniform-input"
                    value={Math.max(0, remainingSP - (parseFloat(useSP) || 0)).toFixed(2)}
                    style={{ width: '75px', height: '32px', backgroundColor: '#333', color: '#999' }}
                  />
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                  <label style={{ fontSize: '11px', color: '#bfa15f', textTransform: 'uppercase', margin: 0, fontWeight: 'bold' }}>Extra Remarks</label>
                  <input
                    type="text"
                    className="uniform-input"
                    value={actionRemarks}
                    onChange={(e) => setActionRemarks(e.target.value)}
                    style={{ width: '130px', height: '32px' }}
                    placeholder="Optional note"
                  />
                </div>

                <button
                  type="button"
                  className="btn-add"
                  onClick={handleAddCustomerAction}
                  disabled={remainingSP <= 0}
                  style={{ padding: '0 18px', height: '32px', fontSize: '13px', borderRadius: '4px', opacity: remainingSP <= 0 ? 0.5 : 1 }}
                >
                  Add
                </button>
              </div>
            </div>

            {customerActionsList.length > 0 && (
              <div style={{ marginTop: '15px', overflowX: 'auto' }}>
                <table className="items-table" style={{ width: '100%', fontSize: '13px' }}>
                  <thead>
                    <tr>
                      <th style={{ width: '60px' }}>Action</th>
                      <th>Type</th>
                      <th>Sub Type</th>
                      <th>For ID</th>
                      <th>For Name</th>
                      <th>Use SP</th>
                      <th>Remarks (Auto + Optional)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {customerActionsList.map((action, idx) => (
                      <tr key={idx}>
                        <td style={{ textAlign: 'center' }}>
                          <button
                            type="button"
                            className="btn-remove"
                            onClick={() => setCustomerActionsList(customerActionsList.filter((_, i) => i !== idx))}
                            style={{ padding: '2px 8px', fontSize: '12px' }}
                          >
                            X
                          </button>
                        </td>
                        <td>{action.type}</td>
                        <td>{action.subType || '-'}</td>
                        <td>{action.forId || '-'}</td>
                        <td>{action.forName || '-'}</td>
                        <td>{action.useSP || '0'}</td>
                        <td>{action.remarks ? `${action.remarks} | ${unholdRemarkPreview}` : unholdRemarkPreview}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="final-actions" style={{ justifyContent: 'flex-end', marginTop: '18px' }}>
              <button
                type="button"
                className="btn-makebill"
                onClick={handleSubmitUnhold}
                disabled={submitting || customerActionsList.length === 0 || remainingSP > 0.01}
                style={{ opacity: submitting || customerActionsList.length === 0 || remainingSP > 0.01 ? 0.5 : 1 }}
              >
                {submitting ? 'Posting...' : 'Post to Adjust SP (Unhold)'}
              </button>
              <button
                type="button"
                className="btn-reset"
                onClick={() => {
                  setSelectedBill(null);
                  resetSpForm();
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default UnholdSales;

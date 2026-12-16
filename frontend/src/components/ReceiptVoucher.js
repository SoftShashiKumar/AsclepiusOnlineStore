import React, { useState, useEffect, useRef, useContext } from 'react';
import { baseURL, getCurrentFirmId } from '../apiConfig';
import { FirmProfileContext } from '../context/FirmProfileContext';
import axios from 'axios';
import './ReceiptVoucher.css';
import ShareBillModal from './ShareBillModal';

const ReceiptVoucher = () => {
  const { firmProfile } = useContext(FirmProfileContext);

  // Voucher Meta States
  const [receiptId, setReceiptId] = useState('');
  const [isShareModalOpen, setIsShareModalOpen] = useState(false);
  const [savedReceiptInfo, setSavedReceiptInfo] = useState(null);
  const [currentDate, setCurrentDate] = useState(() => {
    const today = new Date();
    return today.toISOString().split('T')[0];
  });

  // Customers Master State
  const [customersList, setCustomersList] = useState([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState('');
  const [selectedCustomerName, setSelectedCustomerName] = useState('');
  const [currentDues, setCurrentDues] = useState(0);
  const [currentAdvSp, setCurrentAdvSp] = useState(0);

  // Search Inputs for Customer Comboboxes
  const [dsCodeSearch, setDsCodeSearch] = useState('');
  const [nameSearch, setNameSearch] = useState('');
  const [mobileSearch, setMobileSearch] = useState('');
  const [addressSearch, setAddressSearch] = useState('');

  // Dropdown Open Tracker: null | 'ds' | 'name' | 'mobile' | 'address'
  const [activeDropdown, setActiveDropdown] = useState(null);

  // Buy SP & Bill Ref States (No Paid Against dropdown — auto-calculated from customer balance)
  const [buySp, setBuySp] = useState('0');
  const [forBillNo, setForBillNo] = useState('');

  // --- SP CALCULATION & ACTION STATES (Same as Sales page, Calculation Mode: Advance only) ---
  const [spCalculationType, setSpCalculationType] = useState('Advance');
  const [selectedActionTypes, setSelectedActionTypes] = useState([]);
  const [activationSubAction, setActivationSubAction] = useState('');
  const [repurchaseSubAction, setRepurchaseSubAction] = useState('');
  const [forId, setForId] = useState('');
  const [forName, setForName] = useState('');
  const [useSP, setUseSP] = useState('');
  const [actionRemarks, setActionRemarks] = useState('');
  const [customerActionsList, setCustomerActionsList] = useState([]);

  // Payment Mode & Amount States
  const [mode, setMode] = useState('Cash');
  const [amount, setAmount] = useState('');
  const [cashAmount, setCashAmount] = useState('');
  const [upiAmount, setUpiAmount] = useState('');
  const [remarks, setRemarks] = useState('');
  const [loading, setLoading] = useState(false);

  // Refs for Click-Outside Detection
  const dsComboboxRef = useRef(null);
  const nameComboboxRef = useRef(null);
  const mobileComboboxRef = useRef(null);
  const addressComboboxRef = useRef(null);
  const spForIdRef = useRef(null);
  const spForNameRef = useRef(null);

  // Add New Customer Modal States (for "+ New" in Customer Details & SP Calculation)
  const [isCustomerModalOpen, setIsCustomerModalOpen] = useState(false);
  const [newCustomerTarget, setNewCustomerTarget] = useState('customer'); // 'customer' | 'sp_for'
  const [isSavingCustomer, setIsSavingCustomer] = useState(false);
  const [modalCustomerForm, setModalCustomerForm] = useState({
    cname: '',
    mobile1: '',
    mobile2: '',
    email: '',
    ds_id: '',
    address: '',
    remarks: ''
  });

  const handleClearModalCustomer = () => {
    setModalCustomerForm({
      cname: '',
      mobile1: '',
      mobile2: '',
      email: '',
      ds_id: '',
      address: '',
      remarks: ''
    });
  };

  const handleOpenAddCustomerModal = (target = 'customer') => {
    setNewCustomerTarget(target);
    handleClearModalCustomer();
    setIsCustomerModalOpen(true);
  };

  const handleModalCustomerChange = (e) => {
    const { name, value } = e.target;
    if (name === 'mobile1' || name === 'mobile2') {
      const cleanDigits = value.replace(/\D/g, '').slice(0, 10);
      setModalCustomerForm(prev => ({ ...prev, [name]: cleanDigits }));
    } else {
      setModalCustomerForm(prev => ({ ...prev, [name]: value }));
    }
  };

  const handleSaveNewCustomer = async (e) => {
    if (e) e.preventDefault();

    if (!modalCustomerForm.cname.trim()) {
      alert("⚠️ Customer Name dalna zaroori hai!");
      return;
    }

    const cleanMob1 = (modalCustomerForm.mobile1 || '').replace(/\D/g, '');
    if (!cleanMob1) {
      alert("⚠️ Customer ka 10-digit Mobile Number dalna anivarya (mandatory) hai!");
      return;
    }
    if (cleanMob1.length !== 10) {
      alert(`⚠️ Mobile Number bilkul 10 digits ka hona chahiye! (Aapne abhi ${cleanMob1.length} digits dale hain)`);
      return;
    }
    if (!['6', '7', '8', '9'].includes(cleanMob1[0])) {
      alert("⚠️ Mobile Number sahi nahi hai! Indian mobile number 6, 7, 8 ya 9 se shuru hona chahiye.");
      return;
    }

    let cleanMob2 = '';
    if (modalCustomerForm.mobile2) {
      cleanMob2 = modalCustomerForm.mobile2.replace(/\D/g, '');
      if (cleanMob2.length !== 10) {
        alert(`⚠️ Mobile 2 bilkul 10 digits ka hona chahiye! (Aapne abhi ${cleanMob2.length} digits dale hain)`);
        return;
      }
      if (!['6', '7', '8', '9'].includes(cleanMob2[0])) {
        alert("⚠️ Mobile 2 sahi nahi hai! Indian mobile number 6, 7, 8 ya 9 se shuru hona chahiye.");
        return;
      }
      if (cleanMob1 === cleanMob2) {
        alert("⚠️ Mobile 1 aur Mobile 2 dono same nahi ho sakte!");
        return;
      }
    }

    const formattedCName = modalCustomerForm.cname
      .trim()
      .split(/\s+/)
      .map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
      .join(' ');

    setIsSavingCustomer(true);
    try {
      const firmId = firmProfile?.firm_id || getCurrentFirmId();
      const payload = {
        cname: formattedCName,
        mobile1: cleanMob1,
        mobile: cleanMob1,
        mobile2: cleanMob2,
        email: modalCustomerForm.email.trim(),
        ds_id: modalCustomerForm.ds_id.trim(),
        address: modalCustomerForm.address.trim(),
        remarks: modalCustomerForm.remarks.trim() || 'Created via Receipt Voucher',
        firm_id: firmId
      };

      const response = await fetch(`${baseURL}/api/customers/add/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(firmId ? { 'X-Firm-ID': firmId } : {})
        },
        body: JSON.stringify(payload)
      });

      const result = await response.json();
      if (result.success) {
        alert(result.message || "Customer safaltapoorvak save ho gaya!");

        const custRes = await fetch(`${baseURL}/api/get_customers/${firmId ? `?firm_id=${firmId}` : ''}`, {
          headers: { ...(firmId ? { 'X-Firm-ID': firmId } : {}) }
        });
        const custData = await custRes.json();
        let updatedList = [];
        if (custData.success && custData.customers) {
          updatedList = custData.customers;
          setCustomersList(updatedList);
        }

        let newCust = null;
        if (result.customer && result.customer.id) {
          newCust = updatedList.find(c => c.id === result.customer.id) || result.customer;
        } else {
          newCust = updatedList.find(c => payload.ds_id && c.ds_id === payload.ds_id) || {
            id: result.customer_id || Date.now(),
            name: formattedCName,
            ds_id: payload.ds_id,
            mobile: payload.mobile,
            address: payload.address,
            email: payload.email,
            current_dues: 0,
            advanced_sp: 0
          };
        }

        if (newCust) {
          if (newCustomerTarget === 'sp_for' && selectedCustomerId) {
            setForId(newCust.ds_id || '');
            setForName(newCust.name || '');
          } else {
            handleSelectCustomer(newCust);
            if (spCalculationType !== 'Adjust') {
              setForId(newCust.ds_id || '');
              setForName(newCust.name || '');
            }
          }
        }

        setIsCustomerModalOpen(false);
      } else {
        alert("Customer save nahi ho paya: " + (result.message || ''));
      }
    } catch (err) {
      console.error("Save customer error:", err);
      alert("Server se connect karne me problem aayi!");
    } finally {
      setIsSavingCustomer(false);
    }
  };

  // Initial Data Fetching
  const fetchInitialData = async () => {
    try {
      const firmId = firmProfile?.firm_id || '';
      const res = await axios.get(`${baseURL}/api/receipts/initial-data/${firmId ? `?firm_id=${firmId}` : ''}`);
      if (res.data && res.data.success) {
        setReceiptId(res.data.next_receipt_id);
      }
    } catch (err) {
      console.error("Receipt ID load karne me error:", err);
    }
  };

  const fetchCustomersForReceipt = async () => {
    try {
      const firmId = firmProfile?.firm_id || getCurrentFirmId();
      const response = await fetch(`${baseURL}/api/get_customers/${firmId ? `?firm_id=${firmId}` : ''}`, {
        headers: { ...(firmId ? { 'X-Firm-ID': firmId } : {}) }
      });
      const data = await response.json();
      if (data && data.success && Array.isArray(data.customers)) {
        setCustomersList(data.customers);
      } else {
        setCustomersList([]);
      }
    } catch (error) {
      console.error("Customers load karne me dikkat:", error);
      setCustomersList([]);
    }
  };

  useEffect(() => {
    fetchInitialData();
    fetchCustomersForReceipt();
  }, [firmProfile?.firm_id]);

  // Click Outside to Close Any Open Combobox Dropdown
  useEffect(() => {
    const handleClickOutside = (e) => {
      const isInsideDs = dsComboboxRef.current && dsComboboxRef.current.contains(e.target);
      const isInsideName = nameComboboxRef.current && nameComboboxRef.current.contains(e.target);
      const isInsideMobile = mobileComboboxRef.current && mobileComboboxRef.current.contains(e.target);
      const isInsideAddress = addressComboboxRef.current && addressComboboxRef.current.contains(e.target);
      const isInsideSpForId = spForIdRef.current && spForIdRef.current.contains(e.target);
      const isInsideSpForName = spForNameRef.current && spForNameRef.current.contains(e.target);

      if (!isInsideDs && !isInsideName && !isInsideMobile && !isInsideAddress && !isInsideSpForId && !isInsideSpForName) {
        setActiveDropdown(null);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Universal Customer Selector (Auto-fills all 4 fields respectively)
  const handleSelectCustomer = (customer) => {
    if (!customer) return;
    setSelectedCustomerId(customer.id);
    setSelectedCustomerName(customer.name || '');
    setDsCodeSearch(customer.ds_id || '');
    setNameSearch(customer.name || '');
    setMobileSearch(customer.mobile || '');
    setAddressSearch(customer.address || '');
    setCurrentDues(customer.current_dues || 0);
    setCurrentAdvSp(customer.advanced_sp || 0);
    if (spCalculationType !== 'Adjust') {
      setForId(customer.ds_id || '');
      setForName(customer.name || '');
    }
    setActiveDropdown(null);
  };

  // Clear Customer Selection
  const handleClearCustomer = () => {
    setSelectedCustomerId('');
    setSelectedCustomerName('');
    setDsCodeSearch('');
    setNameSearch('');
    setMobileSearch('');
    setAddressSearch('');
    setCurrentDues(0);
    setCurrentAdvSp(0);
    setForId('');
    setForName('');
    setActiveDropdown(null);
  };

  // Filtered lists for each combobox
  const filteredByDs = customersList.filter(c => {
    if (!dsCodeSearch.trim()) return true;
    return (c.ds_id || '').toLowerCase().includes(dsCodeSearch.trim().toLowerCase());
  });

  const filteredByName = customersList.filter(c => {
    if (!nameSearch.trim()) return true;
    return (c.name || '').toLowerCase().includes(nameSearch.trim().toLowerCase());
  });

  const filteredByMobile = customersList.filter(c => {
    if (!mobileSearch.trim()) return true;
    return (c.mobile || '').includes(mobileSearch.trim()) || (c.mobile2 || '').includes(mobileSearch.trim());
  });

  const filteredByAddress = customersList.filter(c => {
    if (!addressSearch.trim()) return true;
    return (c.address || '').toLowerCase().includes(addressSearch.trim().toLowerCase());
  });

  const filteredSpForId = customersList.filter(c => {
    if (!forId.trim()) return true;
    return (c.ds_id || '').toLowerCase().includes(forId.trim().toLowerCase()) ||
           (c.name || '').toLowerCase().includes(forId.trim().toLowerCase());
  });

  const filteredSpForName = customersList.filter(c => {
    if (!forName.trim()) return true;
    return (c.name || '').toLowerCase().includes(forName.trim().toLowerCase()) ||
           (c.ds_id || '').toLowerCase().includes(forName.trim().toLowerCase());
  });

  const totalBuySP = Math.max(0, Math.round((parseFloat(buySp) || 0) * 100) / 100);
  const distributedSP = customerActionsList.reduce((acc, curr) => acc + (parseFloat(curr.useSP) || 0), 0);
  const remainingSP = Math.max(0, Math.round((totalBuySP - distributedSP) * 100) / 100);

  // Live Due vs Advance breakdown
  const numericAmount = Math.max(0, parseFloat(amount) || 0);
  const currentDueNum = parseFloat(currentDues) || 0;
  const oldDueSettled = currentDueNum > 0 ? Math.round(Math.min(currentDueNum, numericAmount) * 100) / 100 : 0;
  const remainingDueAfterReceipt = currentDueNum > 0 ? Math.round(Math.max(0, currentDueNum - numericAmount) * 100) / 100 : 0;
  const advanceAdded = Math.round(Math.max(0, numericAmount - oldDueSettled) * 100) / 100;
  const totalAdvanceAfterReceipt = Math.round(((currentDueNum < 0 ? Math.abs(currentDueNum) : 0) + advanceAdded) * 100) / 100;
  const hasNewAdvance = Boolean(selectedCustomerId) && advanceAdded > 0;
  const effectiveTotalBuySP = hasNewAdvance ? totalBuySP : 0;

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

  useEffect(() => {
    if (spCalculationType === 'Adjust') {
      setSelectedActionTypes([]);
      setActivationSubAction('');
      setRepurchaseSubAction('');
      setForId('');
      setForName('');
      setActionRemarks('');
      setCustomerActionsList([]);
      setUseSP('');
    }
  }, [spCalculationType]);

  useEffect(() => {
    if (!hasNewAdvance) {
      if (buySp !== '0') setBuySp('0');
      setUseSP('');
      if (customerActionsList.length > 0) {
        setCustomerActionsList([]);
      }
      return;
    }
    if (totalBuySP <= 0) {
      setUseSP('');
      if (customerActionsList.length > 0) {
        setCustomerActionsList([]);
      }
      return;
    }
    if (spCalculationType === 'Adjust') {
      setUseSP('');
      return;
    }
    const rem = Math.max(0, Math.round((totalBuySP - distributedSP) * 100) / 100);
    setUseSP(rem >= 0 ? rem.toString() : '0');
  }, [hasNewAdvance, totalBuySP, distributedSP, spCalculationType]);

  const resetSpCalculationStates = () => {
    setSpCalculationType('Advance');
    setSelectedActionTypes([]);
    setActivationSubAction('');
    setRepurchaseSubAction('');
    setForId('');
    setForName('');
    setUseSP('');
    setActionRemarks('');
    setCustomerActionsList([]);
  };

  const handleAddCustomerAction = () => {
    if (selectedActionTypes.length === 0) {
      alert("Please select Bill Approved, Activation, or Repurchase.");
      return;
    }
    if (selectedActionTypes.includes('Activation') && !activationSubAction) {
      alert("Please select 27, 52, or 100 for Activation.");
      return;
    }
    if (selectedActionTypes.includes('Repurchase') && !repurchaseSubAction) {
      alert("Please select SAO or SGO for Repurchase.");
      return;
    }

    const rem = Math.max(0, Math.round((totalBuySP - distributedSP) * 100) / 100);
    const val = parseFloat(useSP) || 0;
    if (val <= 0 && totalBuySP > 0) {
      alert("Use SP cannot be zero.");
      return;
    }
    if (val > rem + 0.001) {
      alert("Use SP cannot be greater than Remaining SP.");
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
      remarks: actionRemarks
    };
    setCustomerActionsList([...customerActionsList, newAction]);
    setSelectedActionTypes([]);
    setActivationSubAction('');
    setRepurchaseSubAction('');
    setActionRemarks('');
    setForName('');
  };

  const handleReset = () => {
    handleClearCustomer();
    setAmount('');
    setCashAmount('');
    setUpiAmount('');
    setForBillNo('');
    setBuySp('0');
    setRemarks('');
    setMode('Cash');
    resetSpCalculationStates();
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!selectedCustomerId) {
      alert("Kripya kisi Customer ko select kijiye!");
      return;
    }

    if (!amount || parseFloat(amount) <= 0) {
      alert("Kripya sahi Received Amount zaroor bharein!");
      return;
    }

    if (effectiveTotalBuySP > 0 && remainingSP > 0.01) {
      alert("Kripya poora Buy SP SP Calculation box me Add karein!");
      return;
    }

    setLoading(true);

    const selectedCust = customersList.find(c => String(c.id) === String(selectedCustomerId));
    const finalMobile = (mobileSearch || selectedCust?.mobile || selectedCust?.mobile1 || selectedCust?.mobile2 || '').trim();
    const finalName = (nameSearch || selectedCustomerName || selectedCust?.name || '').trim();

    let finalRemarks = remarks;
    if (mode === 'Cash & UPI') {
      const splitInfo = `[Cash: ₹${cashAmount || 0}, UPI: ₹${upiAmount || 0}]`;
      finalRemarks = remarks ? `${splitInfo} - ${remarks}` : splitInfo;
    }

    const currentFirm = firmProfile?.firm_id || getCurrentFirmId();
    const payload = {
      customer_id: selectedCustomerId,
      customer_name: finalName,
      customer_mobile: finalMobile,
      mobile: finalMobile,
      date: currentDate,
      mode: mode,
      amount: parseFloat(amount),
      for_bill_no: forBillNo,
      paid_against: (advanceAdded > 0 || effectiveTotalBuySP > 0) ? 'Advanced' : 'Old Bill',
      buy_sp: effectiveTotalBuySP,
      spCalculationType: effectiveTotalBuySP > 0 ? 'Advance' : 'Regular',
      customerActions: effectiveTotalBuySP > 0 ? customerActionsList : [],
      remarks: finalRemarks,
      firm_id: currentFirm
    };

    try {
      const response = await fetch(`${baseURL}/api/receipts/save/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (response.ok) {
        const contentType = response.headers.get("content-type");

        if (contentType && contentType.includes("application/json")) {
          const jsonData = await response.json();
          alert(jsonData.message || "Receipt Voucher successfully saved!");
        } else {
          const blob = await response.blob();
          const pdfUrl = URL.createObjectURL(blob);
          const fileName = `Receipt_${receiptId}.pdf`;

          // 1. PDF open in new tab
          window.open(pdfUrl, '_blank');

          // 2. Background download trigger
          setTimeout(() => {
            const link = document.createElement('a');
            link.href = pdfUrl;
            link.setAttribute('download', fileName);
            document.body.appendChild(link);
            link.click();
            link.parentNode.removeChild(link);
          }, 500);

          // 3. WhatsApp & QR Share Modal show karna
          const headerMobile = response.headers.get("x-customer-mobile") || response.headers.get("X-Customer-Mobile") || '';
          const targetMobileVal = (finalMobile || headerMobile || selectedCust?.mobile || selectedCust?.mobile1 || '').replace(/\D/g, '').slice(-10);

          setSavedReceiptInfo({
            id: receiptId,
            customerName: finalName,
            mobile: targetMobileVal,
            amount: parseFloat(amount),
            pdfBlobUrl: pdfUrl
          });
          setIsShareModalOpen(true);
        }

        handleReset();

        // Refresh counter & customers
        fetchInitialData();
        fetchCustomersForReceipt();
      } else {
        const errorText = await response.text();
        alert("Voucher not saved: " + errorText);
      }
    } catch (error) {
      console.error("Network Error:", error);
      alert("Backend server se connection fail!");
    }
    setLoading(false);
  };

  return (
    <div className="receipt-container">
      {/* Header Bar matching StockIn */}
      <div className="receipt-header">
        Receipt Voucher
        {firmProfile && firmProfile.firm_name && (
          <span className="receipt-header-firm"> - {firmProfile.firm_name}</span>
        )}
      </div>

      <form onSubmit={handleSubmit}>
        {/* 1. Customer Details Fieldset Box */}
        <fieldset className="receipt-fieldset">
          <legend className="receipt-legend">Customer Details</legend>

          <div className="receipt-form-grid customer-grid">
            {/* Combobox 1: DS Code */}
            <div className="receipt-form-group" ref={dsComboboxRef}>
              <div className="receipt-label-row">
                <label>DS Code</label>
                <span
                  className="receipt-new-link"
                  onClick={() => handleOpenAddCustomerModal('customer')}
                  title="Add New Customer"
                >
                  + New
                </span>
              </div>
              <div className="receipt-combobox-wrapper">
                <input
                  type="text"
                  placeholder="Search DS Code..."
                  value={dsCodeSearch}
                  autoComplete="off"
                  onFocus={() => setActiveDropdown('ds')}
                  onChange={(e) => {
                    setDsCodeSearch(e.target.value);
                    setActiveDropdown('ds');
                    if (selectedCustomerId) setSelectedCustomerId('');
                  }}
                />
                {activeDropdown === 'ds' && (
                  <ul className="receipt-dropdown-list">
                    {filteredByDs.length > 0 ? (
                      filteredByDs.map((c) => (
                        <li
                          key={c.id}
                          className="receipt-dropdown-item"
                          onMouseDown={() => handleSelectCustomer(c)}
                        >
                          <span className="drop-code">{c.ds_id || '(No DS)'}</span>
                          <span className="drop-sub">{c.name} ({c.mobile || '-'})</span>
                        </li>
                      ))
                    ) : (
                      <li className="receipt-dropdown-empty">No matching DS Code found</li>
                    )}
                  </ul>
                )}
              </div>
            </div>

            {/* Combobox 2: Customer Name */}
            <div className="receipt-form-group" ref={nameComboboxRef}>
              <div className="receipt-label-row">
                <label style={{ color: '#00f5d4' }}>Customer Name *</label>
                <span
                  className="receipt-new-link"
                  onClick={() => handleOpenAddCustomerModal('customer')}
                  title="Add New Customer"
                >
                  + New
                </span>
              </div>
              <div className="receipt-combobox-wrapper">
                <input
                  type="text"
                  placeholder="Search Name..."
                  value={nameSearch}
                  autoComplete="off"
                  style={{ borderColor: selectedCustomerId ? '#00f5d4' : '#495057' }}
                  onFocus={() => setActiveDropdown('name')}
                  onChange={(e) => {
                    setNameSearch(e.target.value);
                    setActiveDropdown('name');
                    if (selectedCustomerId) setSelectedCustomerId('');
                  }}
                />
                {activeDropdown === 'name' && (
                  <ul className="receipt-dropdown-list">
                    {filteredByName.length > 0 ? (
                      filteredByName.map((c) => (
                        <li
                          key={c.id}
                          className="receipt-dropdown-item"
                          onMouseDown={() => handleSelectCustomer(c)}
                        >
                          <span className="drop-code">{c.name}</span>
                          <span className="drop-sub">DS: {c.ds_id || '-'} | Mob: {c.mobile || '-'}</span>
                        </li>
                      ))
                    ) : (
                      <li className="receipt-dropdown-empty">No matching Customer found</li>
                    )}
                  </ul>
                )}
              </div>
            </div>

            {/* Combobox 3: Mobile */}
            <div className="receipt-form-group" ref={mobileComboboxRef}>
              <label>Mobile Number</label>
              <div className="receipt-combobox-wrapper">
                <input
                  type="text"
                  placeholder="Search Mobile..."
                  value={mobileSearch}
                  autoComplete="off"
                  onFocus={() => setActiveDropdown('mobile')}
                  onChange={(e) => {
                    setMobileSearch(e.target.value);
                    setActiveDropdown('mobile');
                    if (selectedCustomerId) setSelectedCustomerId('');
                  }}
                />
                {activeDropdown === 'mobile' && (
                  <ul className="receipt-dropdown-list">
                    {filteredByMobile.length > 0 ? (
                      filteredByMobile.map((c) => (
                        <li
                          key={c.id}
                          className="receipt-dropdown-item"
                          onMouseDown={() => handleSelectCustomer(c)}
                        >
                          <span className="drop-code">{c.mobile || '(No Mobile)'}</span>
                          <span className="drop-sub">{c.name} (DS: {c.ds_id || '-'})</span>
                        </li>
                      ))
                    ) : (
                      <li className="receipt-dropdown-empty">No matching Mobile found</li>
                    )}
                  </ul>
                )}
              </div>
            </div>

            {/* Combobox 4: Address */}
            <div className="receipt-form-group" ref={addressComboboxRef}>
              <label>Address</label>
              <div className="receipt-combobox-wrapper">
                <input
                  type="text"
                  placeholder="Search Address..."
                  value={addressSearch}
                  autoComplete="off"
                  onFocus={() => setActiveDropdown('address')}
                  onChange={(e) => {
                    setAddressSearch(e.target.value);
                    setActiveDropdown('address');
                    if (selectedCustomerId) setSelectedCustomerId('');
                  }}
                />
                {activeDropdown === 'address' && (
                  <ul className="receipt-dropdown-list">
                    {filteredByAddress.length > 0 ? (
                      filteredByAddress.map((c) => (
                        <li
                          key={c.id}
                          className="receipt-dropdown-item"
                          onMouseDown={() => handleSelectCustomer(c)}
                        >
                          <span className="drop-code">{c.address || '(No Address)'}</span>
                          <span className="drop-sub">{c.name} (DS: {c.ds_id || '-'})</span>
                        </li>
                      ))
                    ) : (
                      <li className="receipt-dropdown-empty">No matching Address found</li>
                    )}
                  </ul>
                )}
              </div>
            </div>
          </div>

          {/* Dues & Advanced SP Indicator */}
          {selectedCustomerId && (
            <div
              className="receipt-dues-box"
              style={{
                backgroundColor: currentDues < 0 ? 'rgba(40, 167, 69, 0.15)' : (currentDues > 0 ? 'rgba(220, 53, 69, 0.15)' : 'rgba(0, 245, 212, 0.1)'),
                borderColor: currentDues < 0 ? '#28a745' : (currentDues > 0 ? '#dc3545' : '#00f5d4')
              }}
            >
              <div className="dues-left">
                <span className="dues-title">
                  {currentDues < 0 ? '🟢 Advance Amount Available:' : (currentDues > 0 ? '⚠️ Current Outstanding Dues:' : 'ℹ️ Dues Balance:')}
                </span>
                <span
                  className="dues-value"
                  style={{ color: currentDues < 0 ? '#28a745' : (currentDues > 0 ? '#dc3545' : '#00f5d4') }}
                >
                  ₹{Math.abs(parseFloat(currentDues || 0)).toLocaleString('en-IN')}
                </span>
                {currentDues === 0 && <span style={{ color: '#aaa', marginLeft: '5px' }}>(Nil)</span>}
              </div>

              <div className="dues-right">
                {currentAdvSp > 0 && (
                  <span className="badge-adv-sp">
                    💎 Advanced SP: <strong>{parseFloat(currentAdvSp).toFixed(2)} SP</strong>
                  </span>
                )}
                <button
                  type="button"
                  className="btn-clear-customer"
                  onClick={handleClearCustomer}
                  title="Clear Customer Selection"
                >
                  ✕ Clear
                </button>
              </div>
            </div>
          )}
        </fieldset>

        {/* 2. Voucher & Payment Details Fieldset Box */}
        <fieldset className="receipt-fieldset">
          <legend className="receipt-legend">Voucher & Payment Details</legend>

          <div className="receipt-voucher-inline-row">
            {/* Receipt ID */}
            <div className="receipt-form-group" style={{ flex: '0.7 1 95px' }}>
              <label>Receipt ID</label>
              <input
                type="text"
                value={receiptId ? `REC-${receiptId}` : 'Loading...'}
                disabled
                className="input-disabled"
              />
            </div>

            {/* Date */}
            <div className="receipt-form-group" style={{ flex: '0.9 1 125px' }}>
              <label>Date</label>
              <input
                type="date"
                value={currentDate}
                onChange={(e) => setCurrentDate(e.target.value)}
              />
            </div>

            {/* For Bill No. (Optional) */}
            <div className="receipt-form-group" style={{ flex: '0.85 1 115px' }}>
              <label>For Bill No.</label>
              <input
                type="text"
                placeholder="Ex: INV-1024"
                value={forBillNo}
                onChange={(e) => setForBillNo(e.target.value)}
              />
            </div>

            {/* Payment Mode */}
            <div className="receipt-form-group" style={{ flex: '0.9 1 125px' }}>
              <label>Payment Mode</label>
              <select
                value={mode}
                onChange={(e) => {
                  const newMode = e.target.value;
                  setMode(newMode);
                  if (newMode === 'Cash & UPI') {
                    setCashAmount(amount);
                    setUpiAmount(0);
                  }
                }}
              >
                <option value="Cash">💵 Cash</option>
                <option value="UPI">📱 UPI</option>
                <option value="Cash & UPI">🔀 Cash & UPI</option>
              </select>
            </div>

            {/* Received Amount */}
            <div className="receipt-form-group" style={{ flex: '1 1 135px' }}>
              <label style={{ color: '#00f5d4', fontWeight: 'bold' }}>Received Amount (₹) *</label>
              <input
                type="number"
                step="1"
                min="1"
                placeholder="0"
                value={amount}
                required
                style={{ borderColor: '#00f5d4', fontWeight: 'bold' }}
                onChange={(e) => {
                  const tot = e.target.value;
                  setAmount(tot);
                  if (mode === 'Cash & UPI') {
                    setCashAmount(tot);
                    setUpiAmount(0);
                  }
                }}
              />
            </div>

            {/* If Cash & UPI: Split inputs */}
            {mode === 'Cash & UPI' && (
              <>
                <div className="receipt-form-group" style={{ flex: '0.8 1 105px' }}>
                  <label style={{ color: '#bfa15f', fontWeight: 'bold' }}>💵 Cash (₹)</label>
                  <input
                    type="number"
                    step="0.01"
                    placeholder="0.00"
                    value={cashAmount}
                    onChange={(e) => {
                      const cashVal = parseFloat(e.target.value) || 0;
                      setCashAmount(e.target.value);
                      const tot = parseFloat(amount) || 0;
                      const remUpi = tot - cashVal;
                      setUpiAmount(remUpi >= 0 ? remUpi : 0);
                    }}
                  />
                </div>

                <div className="receipt-form-group" style={{ flex: '0.8 1 105px' }}>
                  <label style={{ color: '#bfa15f', fontWeight: 'bold' }}>📱 UPI (₹)</label>
                  <input
                    type="number"
                    step="0.01"
                    placeholder="0.00"
                    value={upiAmount}
                    onChange={(e) => {
                      const upiVal = parseFloat(e.target.value) || 0;
                      setUpiAmount(e.target.value);
                      const tot = parseFloat(amount) || 0;
                      const remCash = tot - upiVal;
                      setCashAmount(remCash >= 0 ? remCash : 0);
                    }}
                  />
                </div>
              </>
            )}

            {/* Remarks / Details */}
            <div className="receipt-form-group" style={{ flex: '1.6 1 180px' }}>
              <label>Remarks / Details</label>
              <input
                type="text"
                placeholder="Ex: Part payment received / Advance booking"
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
              />
            </div>
          </div>

          {/* Live Auto Due-vs-Advance Adjustment Summary */}
          {selectedCustomerId && numericAmount > 0 && (
            <div
              style={{
                marginTop: '14px',
                padding: '10px 14px',
                borderRadius: '6px',
                backgroundColor: 'rgba(0, 245, 212, 0.08)',
                border: '1px solid #00f5d4',
                display: 'flex',
                alignItems: 'center',
                gap: '18px',
                flexWrap: 'wrap',
                fontSize: '13.5px',
                fontWeight: 'bold'
              }}
            >
              {oldDueSettled > 0 && (
                <span style={{ color: '#ff9f43' }}>
                  Old Due Adjusted: ₹{oldDueSettled.toLocaleString('en-IN')}
                </span>
              )}
              {remainingDueAfterReceipt > 0 && (
                <span style={{ color: '#ff5252' }}>
                  Remaining Due: ₹{remainingDueAfterReceipt.toLocaleString('en-IN')}
                </span>
              )}
              {advanceAdded > 0 && (
                <span style={{ color: '#2ecc71' }}>
                  Advance Added: ₹{advanceAdded.toLocaleString('en-IN')}
                </span>
              )}
              {totalAdvanceAfterReceipt > 0 && (
                <span style={{ color: '#00f5d4' }}>
                  (Total Advance After Receipt: ₹{totalAdvanceAfterReceipt.toLocaleString('en-IN')})
                </span>
              )}
              {oldDueSettled > 0 && remainingDueAfterReceipt === 0 && advanceAdded === 0 && (
                <span style={{ color: '#2ecc71' }}>
                  ✅ Old Due Fully Cleared (Balance: ₹0)
                </span>
              )}
            </div>
          )}
        </fieldset>

        {/* 3. SP CALCULATION SECTION (Visible only when payment exceeds dues -> Advance Added > 0) */}
        {hasNewAdvance && (
          <fieldset className="receipt-fieldset receipt-sp-fieldset">
            <legend className="receipt-legend">SP Calculation</legend>

            {/* Header: Calculation Mode + Buy SP side-by-side */}
            <div
              className={`receipt-sp-header ${totalBuySP <= 0 ? 'is-hold' : ''}`}
              style={{ marginBottom: totalBuySP > 0 ? '15px' : '0' }}
            >
              <label className="receipt-sp-mode-label">
                Calculation Mode:
              </label>
              <select
                value={spCalculationType}
                onChange={(e) => setSpCalculationType(e.target.value)}
                className="receipt-sp-select"
                style={{
                  width: '140px',
                  fontWeight: 'bold',
                  color: '#00f5d4',
                  borderColor: '#00f5d4'
                }}
              >
                <option value="Advance">Advance</option>
              </select>

              <label className="receipt-sp-mode-label" style={{ color: '#00f5d4', marginLeft: '10px' }}>
                Buy SP:
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="0"
                value={buySp}
                onFocus={(e) => {
                  if (e.target.value === '0') setBuySp('');
                }}
                onBlur={(e) => {
                  if (e.target.value === '') setBuySp('0');
                }}
                onChange={(e) => {
                  const val = e.target.value;
                  setBuySp(val);
                  if (parseFloat(val) > 0 && selectedCustomerId && !forId && spCalculationType !== 'Adjust') {
                    setForId(dsCodeSearch || '');
                    setForName(nameSearch || selectedCustomerName || '');
                  }
                }}
                className="receipt-sp-input"
                style={{
                  width: '110px',
                  fontWeight: 'bold',
                  borderColor: totalBuySP > 0 ? '#00f5d4' : '#495057'
                }}
              />

              {totalBuySP <= 0 && (
                <span style={{ fontSize: '12.5px', color: '#aaa', fontStyle: 'italic' }}>
                  (SP buy karna ho toh 0 badhayein, warna direct Submit karein)
                </span>
              )}
            </div>

            {totalBuySP > 0 && (spCalculationType === 'Hold' ? (
              <div className="receipt-sp-hold-banner">
                ⏸️ <strong>SP on Hold:</strong> All SP adjustment options are hidden. Submit is enabled, and Buy SP ({totalBuySP.toFixed(2)}) will be recorded as <strong>Hold</strong> in Adjust SP Settlement.
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', alignItems: 'flex-end', gap: '20px', flexWrap: 'wrap', opacity: spCalculationType === 'Adjust' ? 0.5 : 1 }}>
                  {/* Action Type Checkboxes */}
                  <div style={{ display: 'flex', gap: '15px', alignItems: 'center', minHeight: '35px', flexWrap: 'wrap' }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '14px', color: '#eee' }}>
                      <input type="checkbox" value="Bill Approved" disabled={spCalculationType === 'Adjust'} checked={selectedActionTypes.includes('Bill Approved')} onChange={() => handleActionTypeToggle('Bill Approved')} style={{ accentColor: '#ff7300', width: '16px', height: '16px' }} /> Bill Approved
                    </label>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '14px', color: '#eee' }}>
                        <input type="checkbox" value="Activation" disabled={spCalculationType === 'Adjust'} checked={selectedActionTypes.includes('Activation')} onChange={() => handleActionTypeToggle('Activation')} style={{ accentColor: '#ff7300', width: '16px', height: '16px' }} /> Activation
                      </label>
                      {selectedActionTypes.includes('Activation') && (
                        <div className="receipt-sp-subbox">
                          <label style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '12px', color: '#eee' }}>
                            <input type="radio" name="receiptActSubType" value="27" disabled={spCalculationType === 'Adjust'} checked={activationSubAction === '27'} onChange={(e) => setActivationSubAction(e.target.value)} style={{ accentColor: '#00f5d4', width: '14px', height: '14px' }} /> 27
                          </label>
                          <label style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '12px', color: '#eee' }}>
                            <input type="radio" name="receiptActSubType" value="52" disabled={spCalculationType === 'Adjust'} checked={activationSubAction === '52'} onChange={(e) => setActivationSubAction(e.target.value)} style={{ accentColor: '#00f5d4', width: '14px', height: '14px' }} /> 52
                          </label>
                          <label style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '12px', color: '#eee' }}>
                            <input type="radio" name="receiptActSubType" value="100" disabled={spCalculationType === 'Adjust'} checked={activationSubAction === '100'} onChange={(e) => setActivationSubAction(e.target.value)} style={{ accentColor: '#00f5d4', width: '14px', height: '14px' }} /> 100
                          </label>
                        </div>
                      )}
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '14px', color: '#eee' }}>
                        <input type="checkbox" value="Repurchase" disabled={spCalculationType === 'Adjust'} checked={selectedActionTypes.includes('Repurchase')} onChange={() => handleActionTypeToggle('Repurchase')} style={{ accentColor: '#ff7300', width: '16px', height: '16px' }} /> Repurchase
                      </label>
                      {selectedActionTypes.includes('Repurchase') && (
                        <div className="receipt-sp-subbox">
                          <label style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '12px', color: '#eee' }}>
                            <input type="radio" name="receiptRepSubType" value="SAO" disabled={spCalculationType === 'Adjust'} checked={repurchaseSubAction === 'SAO'} onChange={(e) => setRepurchaseSubAction(e.target.value)} style={{ accentColor: '#00f5d4', width: '14px', height: '14px' }} /> SAO
                          </label>
                          <label style={{ display: 'flex', alignItems: 'center', gap: '4px', cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer', whiteSpace: 'nowrap', fontSize: '12px', color: '#eee' }}>
                            <input type="radio" name="receiptRepSubType" value="SGO" disabled={spCalculationType === 'Adjust'} checked={repurchaseSubAction === 'SGO'} onChange={(e) => setRepurchaseSubAction(e.target.value)} style={{ accentColor: '#00f5d4', width: '14px', height: '14px' }} /> SGO
                          </label>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Input Fields Row with Searchable Comboboxes for For ID and For Name */}
                  <div style={{ display: 'flex', alignItems: 'flex-end', gap: '12px', flexWrap: 'wrap' }}>
                    {/* Searchable Combobox: For ID */}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', position: 'relative' }} ref={spForIdRef}>
                      <div className="receipt-label-row" style={{ marginBottom: 0, width: '140px' }}>
                        <label className="receipt-sp-field-label">For ID</label>
                        <span
                          className={`receipt-new-link ${spCalculationType === 'Adjust' ? 'disabled' : ''}`}
                          onClick={() => handleOpenAddCustomerModal('sp_for')}
                          title="Add New Customer"
                        >
                          + New
                        </span>
                      </div>
                      <div className="sales-combobox-wrapper">
                        <input
                          type="text"
                          className="receipt-sp-input"
                          value={forId}
                          disabled={spCalculationType === 'Adjust'}
                          autoComplete="off"
                          onFocus={() => setActiveDropdown('sp_for_id')}
                          onChange={(e) => {
                            const val = e.target.value;
                            setForId(val);
                            setActiveDropdown('sp_for_id');
                            const query = val.trim().toLowerCase();
                            if (query) {
                              const match = customersList.find(c => (c.ds_id || '').toLowerCase() === query);
                              if (match) setForName(match.name || '');
                            }
                          }}
                          style={{ width: '140px' }}
                          placeholder="Search / For ID"
                        />
                        {activeDropdown === 'sp_for_id' && spCalculationType !== 'Adjust' && (
                          <ul className="sales-dropdown-list receipt-sp-dropdown" style={{ minWidth: '220px' }}>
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

                    {/* Searchable Combobox: For Name */}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', position: 'relative' }} ref={spForNameRef}>
                      <div className="receipt-label-row" style={{ marginBottom: 0, width: '165px' }}>
                        <label className="receipt-sp-field-label">For Name</label>
                        <span
                          className={`receipt-new-link ${spCalculationType === 'Adjust' ? 'disabled' : ''}`}
                          onClick={() => handleOpenAddCustomerModal('sp_for')}
                          title="Add New Customer"
                        >
                          + New
                        </span>
                      </div>
                      <div className="sales-combobox-wrapper">
                        <input
                          type="text"
                          className="receipt-sp-input"
                          value={forName}
                          disabled={spCalculationType === 'Adjust'}
                          autoComplete="off"
                          onFocus={() => setActiveDropdown('sp_for_name')}
                          onChange={(e) => {
                            const val = e.target.value;
                            setForName(val);
                            setActiveDropdown('sp_for_name');
                            const query = val.trim().toLowerCase();
                            if (query) {
                              const match = customersList.find(c => (c.name || '').toLowerCase() === query);
                              if (match && match.ds_id) setForId(match.ds_id);
                            }
                          }}
                          style={{ width: '165px' }}
                          placeholder="Search / For Name"
                        />
                        {activeDropdown === 'sp_for_name' && spCalculationType !== 'Adjust' && (
                          <ul className="sales-dropdown-list receipt-sp-dropdown" style={{ minWidth: '220px' }}>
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

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                      <label className="receipt-sp-field-label">Use SP</label>
                      <input type="number" step="0.01" className="receipt-sp-input" value={useSP} disabled={spCalculationType === 'Adjust'} onChange={(e) => setUseSP(e.target.value)} style={{ width: '75px' }} />
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                      <label className="receipt-sp-field-label">Remain SP</label>
                      <input type="text" readOnly disabled={spCalculationType === 'Adjust'} className="receipt-sp-input input-disabled" value={spCalculationType === 'Adjust' ? '0.00' : (remainingSP - (parseFloat(useSP) || 0)).toFixed(2)} style={{ width: '75px' }} />
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                      <label className="receipt-sp-field-label">Remarks</label>
                      <input type="text" className="receipt-sp-input" value={actionRemarks} disabled={spCalculationType === 'Adjust'} onChange={(e) => setActionRemarks(e.target.value)} style={{ width: '130px' }} placeholder="Remarks" />
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column' }}>
                      <button
                        type="button"
                        className="btn-add"
                        onClick={handleAddCustomerAction}
                        disabled={spCalculationType === 'Adjust' || (totalBuySP > 0 && remainingSP <= 0)}
                        style={{ padding: '0 20px', height: '35px', fontSize: '13.5px', borderRadius: '4px', opacity: (spCalculationType === 'Adjust' || (totalBuySP > 0 && remainingSP <= 0)) ? 0.5 : 1, cursor: spCalculationType === 'Adjust' ? 'not-allowed' : 'pointer' }}
                      >
                        Add
                      </button>
                    </div>
                  </div>
                </div>

                {/* Datagrid / Table */}
                {customerActionsList.length > 0 && (
                  <div style={{ marginTop: '15px', overflowX: 'auto', borderRadius: '4px', border: '1px solid #343a40' }}>
                    <table className="receipt-sp-table">
                      <thead>
                        <tr>
                          <th style={{ width: '60px', textAlign: 'center' }}>Action</th>
                          <th>Type</th>
                          <th>Sub Type</th>
                          <th>For ID</th>
                          <th>For Name</th>
                          <th>Use SP</th>
                          <th>Remarks</th>
                        </tr>
                      </thead>
                      <tbody>
                        {customerActionsList.map((action, idx) => (
                          <tr key={idx}>
                            <td style={{ textAlign: 'center' }}>
                              <button
                                type="button"
                                className="btn-remove"
                                onClick={() => {
                                  const newList = customerActionsList.filter((_, i) => i !== idx);
                                  setCustomerActionsList(newList);
                                }}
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
                            <td>{action.remarks || '-'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            ))}
          </fieldset>
        )}

        {/* Action Buttons Bar */}
        <div className="receipt-actions-bar">
          <button
            type="submit"
            disabled={loading || (effectiveTotalBuySP > 0 && remainingSP > 0.01)}
            className="btn-save-receipt"
          >
            {loading ? 'Saving Receipt...' : '🚀 Submit & Open PDF'}
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="btn-reset-receipt"
          >
            🔄 Reset
          </button>
        </div>
      </form>
      {/* NEW CUSTOMER POPUP MODAL ("+ New" in Customer Details & SP Calculation) */}
      {isCustomerModalOpen && (
        <div className="customer-modal-overlay" onClick={() => setIsCustomerModalOpen(false)}>
          <div className="customer-modal-content" onClick={(e) => e.stopPropagation()}>
            <div className="customer-modal-header">
              <h3>➕ Add New Customer / Direct Seller</h3>
              <button
                type="button"
                className="customer-modal-close-btn"
                onClick={() => setIsCustomerModalOpen(false)}
                title="Close"
              >
                ✕
              </button>
            </div>

            <div className="customer-modal-body">
              <div className="form-row-multi">
                <div className="form-group-row">
                  <label>ID</label>
                  <div className="readonly-id-box">
                    (Auto Generated)
                  </div>
                </div>
                <div className="form-group-row">
                  <label>Name</label>
                  <input
                    type="text"
                    name="cname"
                    value={modalCustomerForm.cname}
                    onChange={handleModalCustomerChange}
                    placeholder="Type customer name"
                    autoFocus
                  />
                </div>
              </div>

              <div className="form-row-multi">
                <div className="form-group-row">
                  <label>
                    Mobile 1 <span style={{ color: '#ff4d4f' }}>*</span>
                  </label>
                  <input
                    type="tel"
                    name="mobile1"
                    value={modalCustomerForm.mobile1}
                    onChange={handleModalCustomerChange}
                    placeholder="10-digit primary mobile"
                    maxLength={10}
                  />
                  <small style={{ fontSize: '11px', marginTop: '3px', display: 'block', color: !modalCustomerForm.mobile1 ? '#ff7875' : modalCustomerForm.mobile1.length === 10 && ['6','7','8','9'].includes(modalCustomerForm.mobile1[0]) ? '#52c41a' : '#faad14' }}>
                    {!modalCustomerForm.mobile1
                      ? '⚠️ 10-digit mobile anivarya hai'
                      : modalCustomerForm.mobile1.length === 10 && ['6','7','8','9'].includes(modalCustomerForm.mobile1[0])
                      ? '✅ Sahi Mobile Number'
                      : `⚠️ ${modalCustomerForm.mobile1.length}/10 digits (6, 7, 8 ya 9 se shuru)`}
                  </small>
                </div>
                <div className="form-group-row">
                  <label>Mobile 2 (Optional)</label>
                  <input
                    type="tel"
                    name="mobile2"
                    value={modalCustomerForm.mobile2}
                    onChange={handleModalCustomerChange}
                    placeholder="Alternative mobile"
                    maxLength={10}
                  />
                  {modalCustomerForm.mobile2 && (
                    <small style={{ fontSize: '11px', marginTop: '3px', display: 'block', color: modalCustomerForm.mobile2.length === 10 && ['6','7','8','9'].includes(modalCustomerForm.mobile2[0]) ? '#52c41a' : '#faad14' }}>
                      {modalCustomerForm.mobile2.length === 10 && ['6','7','8','9'].includes(modalCustomerForm.mobile2[0])
                        ? '✅ Sahi Mobile Number'
                        : `⚠️ ${modalCustomerForm.mobile2.length}/10 digits (6, 7, 8 ya 9 se shuru)`}
                    </small>
                  )}
                </div>
              </div>

              <div className="form-row-multi">
                <div className="form-group-row">
                  <label>Email</label>
                  <input
                    type="email"
                    name="email"
                    value={modalCustomerForm.email}
                    onChange={handleModalCustomerChange}
                    placeholder="e.g. customer@gmail.com"
                  />
                </div>
                <div className="form-group-row">
                  <label>DS Code</label>
                  <input
                    type="text"
                    name="ds_id"
                    value={modalCustomerForm.ds_id}
                    onChange={handleModalCustomerChange}
                    placeholder="Direct Seller Code"
                  />
                </div>
              </div>

              <div className="form-group-row">
                <label>Address</label>
                <textarea
                  name="address"
                  value={modalCustomerForm.address}
                  onChange={handleModalCustomerChange}
                  rows="2"
                  placeholder="Full address details..."
                />
              </div>

              <div className="form-group-row">
                <label>Remarks</label>
                <textarea
                  name="remarks"
                  value={modalCustomerForm.remarks}
                  onChange={handleModalCustomerChange}
                  rows="2"
                  placeholder="Any special notes..."
                />
              </div>
            </div>

            <div className="customer-modal-footer">
              <button
                type="button"
                className="btn-modal-action btn-modal-save"
                onClick={handleSaveNewCustomer}
                disabled={isSavingCustomer}
              >
                {isSavingCustomer ? 'Saving...' : '💾 Save'}
              </button>
              <button
                type="button"
                className="btn-modal-action btn-modal-clear"
                onClick={handleClearModalCustomer}
              >
                🔄 Clear / New
              </button>
              <button
                type="button"
                className="btn-modal-action btn-modal-cancel"
                onClick={() => setIsCustomerModalOpen(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 📱 On-Demand WhatsApp & QR Share Modal */}
      <ShareBillModal
        isOpen={isShareModalOpen}
        onClose={() => setIsShareModalOpen(false)}
        type="receipt"
        id={savedReceiptInfo?.id}
        customerName={savedReceiptInfo?.customerName}
        mobile={savedReceiptInfo?.mobile}
        amount={savedReceiptInfo?.amount}
        pdfBlobUrl={savedReceiptInfo?.pdfBlobUrl}
        onNewBill={handleReset}
      />
    </div>
  );
};

export default ReceiptVoucher;

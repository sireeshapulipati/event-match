import React, { useState, useEffect, useRef } from 'react';
import { 
  Sparkles, 
  Calendar, 
  MapPin, 
  Clock, 
  ChevronDown, 
  ChevronUp, 
  ChevronRight, 
  Send, 
  Plus, 
  Trash2, 
  X, 
  CheckCircle, 
  AlertCircle, 
  AlertTriangle,
  Filter, 
  DollarSign, 
  RefreshCw 
} from 'lucide-react';

const getRegisterUrl = (event) => {
  if (!event) return '#';
  
  // If the event has a specific registration link extracted, use it!
  if (event.registration_link && event.registration_link !== 'Unknown' && (event.registration_link.startsWith('http://') || event.registration_link.startsWith('https://'))) {
    return event.registration_link;
  }
  
  // If location is a URL, use it directly
  if (event.location && (event.location.startsWith('http://') || event.location.startsWith('https://'))) {
    return event.location;
  }
  
  // Luma events: format 'luma-evt-xxx' or similar
  if (event.id && event.id.startsWith('luma-')) {
    const lumaId = event.id.replace('luma-', '');
    return `https://lu.ma/${lumaId}`;
  }
  
  // Eventbrite events
  if (event.id && event.id.startsWith('eventbrite-')) {
    const ebId = event.id.replace('eventbrite-', '');
    return `https://www.eventbrite.com/e/${ebId}`;
  }
  
  // Fallback to Google Search for the event title
  return `https://www.google.com/search?q=${encodeURIComponent(event.title + ' ' + event.location)}`;
};

export default function App() {
  const [events, setEvents] = useState([]);
  const [chatHistory, setChatHistory] = useState([
    { role: 'concierge', text: "Hello! I am your EventMatch assistant. I've synced your calendar and loaded the top events. Let me know what kind of events you're looking for and in which city (e.g., San Francisco, New York, Seattle), and I'll find and rank the best ones for you!" }
  ]);
  const [userPreferences, setUserPreferences] = useState('');
  const [calendarEvents, setCalendarEvents] = useState([]);
  const [filteredOut, setFilteredOut] = useState([]);
  const [inputMessage, setInputMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const [expandedEventId, setExpandedEventId] = useState(null);
  const [showCalendarModal, setShowCalendarModal] = useState(false);
  const [selectedEvent, setSelectedEvent] = useState(null);
  
  // Gmail Sync states
  const [gmailStatus, setGmailStatus] = useState('disconnected');
  const [isSyncingGmail, setIsSyncingGmail] = useState(false);

  const fetchGmailStatus = async () => {
    try {
      const res = await fetch('/api/gmail/status');
      if (res.ok) {
        const data = await res.json();
        setGmailStatus(data.status);
      }
    } catch (err) {
      console.error("Error fetching Gmail status:", err);
    }
  };

  const handleConnectGmail = async (mode) => {
    setIsSyncingGmail(true);
    try {
      const res = await fetch('/api/gmail/auth', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode })
      });
      if (res.ok) {
        const data = await res.json();
        if (data.status === 'redirect') {
          window.location.href = data.url;
          return;
        }
        setGmailStatus(data.status);
        fetchEvents();
      } else {
        const errData = await res.json().catch(() => ({}));
        alert(errData.message || "Failed to connect Gmail. Please check if credentials.json is configured.");
      }
    } catch (err) {
      console.error("Error connecting Gmail:", err);
      alert("Connection failed. Please check if the server is running.");
    } finally {
      setIsSyncingGmail(false);
    }
  };
  
  // Ref for auto-scrolling chat
  const chatContainerRef = useRef(null);

  // Calendar form state
  const [newCalTitle, setNewCalTitle] = useState('');
  const [newCalDate, setNewCalDate] = useState('2026-07-04');
  const [newCalStart, setNewCalStart] = useState('18:00');
  const [newCalEnd, setNewCalEnd] = useState('20:00');

  useEffect(() => {
    // Fetch initial events and preferences
    fetchEvents();
    // Fetch calendar data
    fetchCalendar();
    // Fetch Gmail status
    fetchGmailStatus();
  }, []);

  useEffect(() => {
    // Scroll to bottom of chat container whenever history changes
    if (chatContainerRef.current) {
      chatContainerRef.current.scrollTo({
        top: chatContainerRef.current.scrollHeight,
        behavior: 'smooth'
      });
    }
  }, [chatHistory, loading]);

  const fetchEvents = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/events');
      if (res.ok) {
        const data = await res.json();
        setEvents(data.top_10 || []);
        setUserPreferences(data.user_preferences || '');
        setFilteredOut(data.filtered_out || []);
      }
    } catch (err) {
      console.error("Error fetching events:", err);
    } finally {
      setLoading(false);
    }
  };

  const fetchCalendar = async () => {
    try {
      const res = await fetch('/api/calendar');
      if (res.ok) {
        const data = await res.json();
        setCalendarEvents(data || []);
      }
    } catch (err) {
      console.error("Error fetching calendar:", err);
    }
  };

  const handleSendMessage = async (e, directText = null) => {
    e?.preventDefault();
    const textToSend = directText || inputMessage;
    if (!textToSend.trim() || loading) return;

    // Append user message
    setChatHistory(prev => [...prev, { role: 'user', text: textToSend }]);
    setInputMessage('');
    setLoading(true);

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: json_str_input(textToSend)
      });
      if (res.ok) {
        const data = await res.json();
        setEvents(data.top_10 || []);
        setUserPreferences(data.user_preferences || '');
        setFilteredOut(data.filtered_out || []);
        setChatHistory(prev => [...prev, { role: 'concierge', text: data.chat_response }]);
      } else {
        setChatHistory(prev => [...prev, { role: 'concierge', text: "Sorry, I ran into an error processing your query. Please try again!" }]);
      }
    } catch (err) {
      console.error("Error sending message:", err);
      setChatHistory(prev => [...prev, { role: 'concierge', text: "Connection failed. Please check if the backend is running." }]);
    } finally {
      setLoading(false);
    }
  };

  const json_str_input = (message) => {
    return JSON.stringify({
      message: message,
      session_id: 'default-session'
    });
  };

  const handleAddCalendarEvent = async (e) => {
    e.preventDefault();
    if (!newCalTitle.trim()) return;

    const newEvent = {
      id: `cal-custom-${Date.now()}`,
      title: newCalTitle,
      date: newCalDate,
      start_time: newCalStart,
      end_time: newCalEnd
    };

    const updatedCalendar = [...calendarEvents, newEvent];
    setCalendarEvents(updatedCalendar);
    setNewCalTitle('');

    // Save to backend calendar file
    await saveCalendar(updatedCalendar);
  };

  const handleDeleteCalendarEvent = async (id) => {
    const updatedCalendar = calendarEvents.filter(e => e.id !== id);
    setCalendarEvents(updatedCalendar);
    await saveCalendar(updatedCalendar);
  };

  const saveCalendar = async (updatedCal) => {
    try {
      const res = await fetch('/api/calendar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updatedCal)
      });
      if (res.ok) {
        // Trigger event refresh immediately to update recommendation filters
        fetchEvents();
      }
    } catch (err) {
      console.error("Error saving calendar:", err);
    }
  };

  const getCategoryColor = (cat) => {
    if (!cat) return 'from-slate-50 to-slate-100 border-slate-200 text-slate-700';
    switch (cat.toLowerCase()) {
      case 'ai':
        return 'from-[#4A154B]/10 to-[#4A154B]/5 border-[#4A154B]/30 text-[#4A154B]';
      case 'tech':
        return 'from-[#00BFA5]/10 to-[#00BFA5]/5 border-[#00BFA5]/30 text-[#00a892]';
      case 'art':
        return 'from-rose-50 to-pink-50 border-rose-200 text-rose-700';
      case 'social':
        return 'from-amber-50 to-orange-50 border-amber-200 text-amber-700';
      default:
        return 'from-slate-50 to-slate-100 border-slate-200 text-slate-700';
    }
  };

  const suggestionChips = [
    "Focus on free AI events on weekends",
    "Suggest some high-energy Tech networking",
    "Show creative Art workshops after 5 PM",
    "Dolores Park picnics or Social mixers",
    "Reset filters to default mix"
  ];

  return (
    <div className="min-h-screen bg-white text-[#4A154B] flex flex-col font-sans">
      {/* HEADER NAVBAR */}
      <header className="border-b border-[#D1C7D6] px-6 py-4 flex items-center justify-between sticky top-0 bg-white/90 backdrop-blur-md z-40">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl btn-grad flex items-center justify-center shadow-md shadow-[#00BFA5]/15">
            <Sparkles className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-bold bg-gradient-to-r from-[#4A154B] to-[#00BFA5] bg-clip-text text-transparent">
              EventMatch
            </h1>
            <p className="text-xs text-[#4A154B]/70 font-medium">Fight your Event FOMO</p>
          </div>
        </div>

        <div className="flex items-center gap-4">
          {/* Gmail Connection Badges */}
          <div className="flex items-center gap-2">
            {gmailStatus === 'live' && (
              <span className="px-3 py-1.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-xs font-semibold flex items-center gap-1.5">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                Gmail Connected
              </span>
            )}
            {gmailStatus === 'sandbox' && (
              <div className="flex items-center gap-2.5">
                <span className="px-3 py-1.5 rounded-full bg-amber-50 text-amber-700 border border-amber-200 text-xs font-semibold flex items-center gap-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-500"></span>
                  Sandbox Mode
                </span>
                <button
                  onClick={() => handleConnectGmail('live')}
                  disabled={isSyncingGmail}
                  className="px-4 py-1.5 rounded-xl bg-gradient-to-r from-[#4A154B] to-[#00BFA5] text-white hover:brightness-105 hover:scale-[1.02] text-xs font-bold flex items-center gap-1.5 transition shadow-sm cursor-pointer disabled:opacity-50"
                  title="Connect your Google/Gmail account"
                >
                  Connect Live Gmail 🔗
                </button>
              </div>
            )}
            {gmailStatus === 'disconnected' && (
              <div className="flex gap-2">
                <button
                  onClick={() => handleConnectGmail('sandbox')}
                  disabled={isSyncingGmail}
                  className="px-3 py-1.5 rounded-full bg-slate-50 hover:bg-slate-100 text-slate-700 border border-slate-200 text-xs font-semibold flex items-center gap-1.5 transition disabled:opacity-50"
                >
                  Mock Gmail
                </button>
                <button
                  onClick={() => handleConnectGmail('live')}
                  disabled={isSyncingGmail}
                  className="px-3 py-1.5 rounded-full bg-[#4A154B]/10 hover:bg-[#4A154B]/20 text-[#4A154B] border border-[#4A154B]/20 text-xs font-semibold flex items-center gap-1.5 transition disabled:opacity-50"
                >
                  Connect Live
                </button>
              </div>
            )}
          </div>

          <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#00BFA5]/10 border border-[#00BFA5]/30 text-[#00a892] text-xs font-semibold">
            <span className="w-2 h-2 rounded-full bg-[#00BFA5] animate-pulse"></span>
            Calendar Synced
          </div>

          <button 
            onClick={() => setShowCalendarModal(true)}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-white hover:bg-slate-50 border border-[#D1C7D6] hover:border-[#4A154B] text-[#4A154B] text-sm font-medium shadow-sm transition duration-200"
          >
            <Calendar className="w-4 h-4 text-[#00BFA5]" />
            Manage Calendar ({calendarEvents.length})
          </button>
        </div>
      </header>

      {/* DASHBOARD BODY */}
      <main className="flex-1 max-w-7xl w-full mx-auto p-4 md:p-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        
        {/* LEFT COLUMN: EVENTS GRID */}
        <section className="lg:col-span-7 flex flex-col gap-6">
          {/* Active preferences card */}
          <div className="glass rounded-2xl p-5 border border-[#D1C7D6]/60 flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="flex items-start gap-4">
              <div className="w-10 h-10 rounded-xl bg-[#4A154B]/5 flex items-center justify-center shrink-0 border border-[#D1C7D6]/60">
                <Filter className="w-5 h-5 text-[#00BFA5]" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-[#4A154B]">Active Vibe Instructions</h3>
                <p className="text-xs text-[#4A154B]/90 font-medium italic mt-1 max-w-xl">
                  "{userPreferences || 'Loading current rules...'}"
                </p>
              </div>
            </div>
            <button 
              onClick={fetchEvents}
              className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 text-xs text-[#4A154B] hover:text-[#4A154B] bg-white border border-[#D1C7D6] hover:border-[#4A154B] rounded-lg shadow-sm transition"
            >
              <RefreshCw className="w-3.5 h-3.5 text-[#00BFA5]" />
              Reload
            </button>
          </div>

          {/* Grid of Top 10 Event Cards */}
          <div className="flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold text-[#4A154B] flex items-center gap-2">
                <Sparkles className="w-5 h-5 text-[#00BFA5]" />
                Your Tailored Top 10 Picks
              </h2>
              <span className="text-xs text-[#4A154B]/70">{events.length} results</span>
            </div>

            {loading && events.length === 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[...Array(10)].map((_, i) => (
                  <div key={i} className="glass rounded-2xl border border-[#D1C7D6]/60 h-[155px] animate-pulse bg-[#D1C7D6]/5"></div>
                ))}
              </div>
            ) : events.length === 0 ? (
              <div className="glass rounded-2xl border border-[#D1C7D6]/60 p-12 text-center flex flex-col items-center justify-center gap-3">
                <AlertCircle className="w-12 h-12 text-[#D1C7D6]" />
                <h3 className="font-semibold text-[#4A154B]">No events matched</h3>
                <p className="text-sm text-[#4A154B]/70 max-w-sm">
                  Try adjusting your calendar slots or clearing active filters to show more events.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {events.map((event) => {
                  return (
                    <div 
                      key={event.id}
                      onClick={() => setSelectedEvent(event)}
                      className="relative glass glass-hover rounded-2xl border border-[#D1C7D6] hover:border-[#4A154B] bg-white p-4 flex flex-col justify-between h-[155px] cursor-pointer transition animate-fade-in"
                    >
                      {/* Top section: Title and Match Score */}
                      <div className="space-y-1">
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="font-bold text-sm text-[#4A154B] line-clamp-2 hover:text-[#00a892] leading-snug">
                            {event.title}
                          </h3>
                          
                          {/* Score Badge */}
                          <div className="shrink-0 flex items-center justify-center px-2 py-1 rounded-lg bg-[#00BFA5]/10 border border-[#00BFA5]/25 text-xs font-extrabold text-[#00a892]">
                            {event.match_percentage || 0}%
                          </div>
                        </div>

                        {/* Category tag */}
                        <div className="flex items-center gap-1.5 mt-1">
                          <span className={`px-2 py-0.5 rounded text-[8px] font-extrabold uppercase tracking-wider border ${getCategoryColor(event.category)}`}>
                            {event.category}
                          </span>
                          {event.source === 'gmail' && (
                            <span className="px-2 py-0.5 rounded text-[8px] font-extrabold uppercase tracking-wider border border-amber-200 bg-amber-50 text-amber-700">
                              Gmail Sync
                            </span>
                          )}
                        </div>
                      </div>

                      {/* Bottom section: Date, Time, and Conflict Icon */}
                      <div className="flex items-end justify-between mt-auto">
                        <div className="space-y-1 text-[11px] text-[#4A154B]/75 font-medium">
                          <div className="flex items-center gap-1">
                            <Calendar className="w-3.5 h-3.5 text-[#00BFA5] shrink-0" />
                            {event.date}
                          </div>
                          <div className="flex items-center gap-1">
                            <Clock className="w-3.5 h-3.5 text-[#00BFA5] shrink-0" />
                            {event.time}
                          </div>
                        </div>

                        {/* Conflict or Registration Link */}
                        <div className="flex items-center gap-2">
                          {event.conflicting_event && (
                            <div 
                              className="text-rose-600 flex items-center gap-1 bg-rose-50 border border-rose-200 px-2 py-1 rounded-lg shadow-sm"
                              title={`Schedule Conflict: ${event.conflicting_event.title}`}
                            >
                              <AlertTriangle className="w-4 h-4 fill-rose-100" />
                              <span className="text-[10px] font-bold">Busy</span>
                            </div>
                          )}
                          <span className="px-2 py-1 rounded-lg bg-[#D1C7D6]/20 border border-[#D1C7D6]/50 text-[#4A154B] font-bold text-[10px]">
                            {event.price}
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Collapsible drawer for calendar filtered events */}
          {filteredOut.length > 0 && (
            <div className="glass rounded-2xl border border-[#D1C7D6] overflow-hidden mt-2 bg-white">
              <div className="bg-[#D1C7D6]/10 px-5 py-3 border-b border-[#D1C7D6] flex justify-between items-center">
                <div className="flex items-center gap-2 text-[#4A154B] text-sm font-semibold">
                  <AlertCircle className="w-4 h-4 text-[#00BFA5]" />
                  Programmatically Filtered Conflicts ({filteredOut.length})
                </div>
                <p className="text-[11px] text-[#4A154B]/60">Time overlaps detected with your calendar</p>
              </div>
              <div className="p-4 max-h-40 overflow-y-auto divide-y divide-[#D1C7D6]/30 text-xs text-[#4A154B]/70">
                {filteredOut.map((e, idx) => (
                  <div 
                    key={e.id || idx} 
                    onClick={() => setSelectedEvent(e)}
                    className="py-2 flex items-center justify-between first:pt-0 last:pb-0 hover:bg-slate-100/50 cursor-pointer px-2 rounded transition"
                  >
                    <span className="font-medium text-[#4A154B] line-clamp-1">{e.title}</span>
                    <span className="text-[10px] text-rose-600 font-mono font-semibold">{e.date} @ {e.time}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* RIGHT COLUMN: SLICK CHAT INTERFACE */}
        <section className="lg:col-span-5 flex flex-col h-[calc(100vh-140px)] sticky top-24 glass rounded-2xl border border-[#D1C7D6] overflow-hidden shadow-lg bg-white">
          {/* Chat Header */}
          <div className="px-5 py-4 border-b border-[#D1C7D6] bg-white flex items-center gap-3">
            <div className="relative">
              <div className="w-10 h-10 rounded-full btn-grad flex items-center justify-center text-white font-bold text-sm shadow">
                AI
              </div>
              <span className="absolute bottom-0 right-0 w-3 h-3 rounded-full bg-emerald-500 border-2 border-white"></span>
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#4A154B]">Concierge Agent</h3>
              <p className="text-[10px] text-[#4A154B]/70 flex items-center gap-1 font-semibold">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                Online & Listening
              </p>
            </div>
          </div>

          {/* Chat Bubble Area */}
          <div ref={chatContainerRef} className="flex-1 p-4 overflow-y-auto space-y-4 flex flex-col bg-slate-50/20">
            {chatHistory.map((msg, i) => (
              <div 
                key={i} 
                className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed shadow-sm ${
                  msg.role === 'user' 
                    ? 'self-end bg-[#4A154B] text-white rounded-br-none' 
                    : 'self-start bg-[#D1C7D6]/10 border border-[#D1C7D6] text-[#4A154B] rounded-bl-none'
                }`}
              >
                {msg.text}
              </div>
            ))}
            
            {loading && (
              <div className="self-start bg-[#D1C7D6]/10 border border-[#D1C7D6] text-[#4A154B] rounded-2xl rounded-bl-none px-4 py-2.5 flex items-center gap-1.5 text-xs shadow-sm">
                <span className="w-1.5 h-1.5 rounded-full bg-[#4A154B] animate-bounce" style={{ animationDelay: '0ms' }}></span>
                <span className="w-1.5 h-1.5 rounded-full bg-[#4A154B] animate-bounce" style={{ animationDelay: '150ms' }}></span>
                <span className="w-1.5 h-1.5 rounded-full bg-[#4A154B] animate-bounce" style={{ animationDelay: '300ms' }}></span>
                <span className="text-[10px] text-[#4A154B]/60 font-medium ml-1">Ranker is vibe checking events...</span>
              </div>
            )}
          </div>

          {/* Suggestion Chips */}
          <div className="p-3 border-t border-[#D1C7D6]/60 bg-white">
            <div className="flex items-center gap-1.5 text-[10px] text-[#4A154B]/70 mb-2 font-bold tracking-wider">
              <Sparkles className="w-3.5 h-3.5 text-[#00BFA5]" />
              QUICK VIBE ADJUSTMENTS
            </div>
            <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-none snap-x">
              {suggestionChips.map((chip, i) => (
                <button
                  key={i}
                  onClick={(e) => handleSendMessage(e, chip)}
                  disabled={loading}
                  className="snap-start shrink-0 px-3 py-1.5 text-[10px] bg-white hover:bg-[#D1C7D6]/10 border border-[#D1C7D6] hover:border-[#4A154B] text-[#4A154B] font-semibold cursor-pointer transition whitespace-nowrap shadow-sm rounded-lg"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>

          {/* Chat Input Bar */}
          <form onSubmit={handleSendMessage} className="p-4 border-t border-[#D1C7D6] bg-white flex gap-2">
            <input 
              type="text" 
              value={inputMessage}
              onChange={(e) => setInputMessage(e.target.value)}
              placeholder="e.g. Find free AI workshops on weekends..."
              disabled={loading}
              className="flex-1 bg-white text-[#4A154B] text-sm px-4 py-2.5 rounded-xl border border-[#D1C7D6] focus:border-[#4A154B] focus:ring-1 focus:ring-[#4A154B]/50 outline-none transition disabled:opacity-50"
            />
            <button 
              type="submit"
              disabled={!inputMessage.trim() || loading}
              className="p-3 rounded-xl btn-grad flex items-center justify-center text-white disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-lg"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </section>

      </main>

      {/* CALENDAR MODAL */}
      {showCalendarModal && (
        <div className="fixed inset-0 bg-[#4A154B]/20 backdrop-blur-md flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-3xl w-full max-w-2xl border border-[#D1C7D6] overflow-hidden shadow-2xl flex flex-col md:flex-row h-[500px]">
            
            {/* Left: Add Calendar Busy Slots Form */}
            <div className="md:w-1/2 p-6 border-b md:border-b-0 md:border-r border-[#D1C7D6] flex flex-col justify-between bg-white">
              <div>
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-base font-bold text-[#4A154B] flex items-center gap-2">
                    <Calendar className="w-5 h-5 text-[#00BFA5]" />
                    Block Busy Time
                  </h3>
                  <button 
                    onClick={() => setShowCalendarModal(false)}
                    className="md:hidden p-1.5 rounded-lg hover:bg-slate-100 text-slate-500"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
                <p className="text-xs text-[#4A154B]/70 leading-relaxed mb-6 font-medium">
                  Add events to your local calendar here. Any concierge event overlapping with these times will be programmatically filtered.
                </p>

                <form onSubmit={handleAddCalendarEvent} className="space-y-4">
                  <div>
                    <label className="block text-[10px] font-bold text-[#4A154B]/60 uppercase tracking-wider mb-1">Event Title</label>
                    <input 
                      type="text"
                      required
                      placeholder="e.g. Dinner, Doctor's appointment"
                      value={newCalTitle}
                      onChange={(e) => setNewCalTitle(e.target.value)}
                      className="w-full text-xs px-3 py-2.5 rounded-lg bg-white border border-[#D1C7D6] focus:border-[#4A154B] focus:ring-1 focus:ring-[#4A154B] outline-none text-[#4A154B]"
                    />
                  </div>
                  <div>
                    <label className="block text-[10px] font-bold text-[#4A154B]/60 uppercase tracking-wider mb-1">Date</label>
                    <input 
                      type="date"
                      required
                      value={newCalDate}
                      min="2026-07-01"
                      max="2026-07-15"
                      onChange={(e) => setNewCalDate(e.target.value)}
                      className="w-full text-xs px-3 py-2.5 rounded-lg bg-white border border-[#D1C7D6] focus:border-[#4A154B] focus:ring-1 focus:ring-[#4A154B] outline-none text-[#4A154B]"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-[10px] font-bold text-[#4A154B]/60 uppercase tracking-wider mb-1">Start Time</label>
                      <input 
                        type="time"
                        required
                        value={newCalStart}
                        onChange={(e) => setNewCalStart(e.target.value)}
                        className="w-full text-xs px-3 py-2.5 rounded-lg bg-white border border-[#D1C7D6] focus:border-[#4A154B] focus:ring-1 focus:ring-[#4A154B] outline-none text-[#4A154B]"
                      />
                    </div>
                    <div>
                      <label className="block text-[10px] font-bold text-[#4A154B]/60 uppercase tracking-wider mb-1">End Time</label>
                      <input 
                        type="time"
                        required
                        value={newCalEnd}
                        onChange={(e) => setNewCalEnd(e.target.value)}
                        className="w-full text-xs px-3 py-2.5 rounded-lg bg-white border border-[#D1C7D6] focus:border-[#4A154B] focus:ring-1 focus:ring-[#4A154B] outline-none text-[#4A154B]"
                      />
                    </div>
                  </div>
                  <button 
                    type="submit" 
                    className="w-full mt-4 py-2.5 rounded-lg btn-grad text-xs font-semibold text-white shadow-md cursor-pointer flex items-center justify-center gap-1.5"
                  >
                    <Plus className="w-4 h-4" /> Add Busy Block
                  </button>
                </form>
              </div>

              <div className="hidden md:block text-[10px] text-[#4A154B]/60 font-semibold">
                EventMatch Calendar Sync Service 2.0
              </div>
            </div>

            {/* Right: Current Calendar List */}
            <div className="md:w-1/2 p-6 flex flex-col justify-between h-full bg-[#D1C7D6]/10">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-bold text-[#4A154B]">Active Busy Blocks</h3>
                <button 
                  onClick={() => setShowCalendarModal(false)}
                  className="hidden md:block p-1.5 rounded-lg hover:bg-[#D1C7D6]/20 text-[#4A154B] cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto space-y-2 pr-1">
                {calendarEvents.length === 0 ? (
                  <div className="h-full flex flex-col items-center justify-center text-center p-6 text-[#4A154B]/70 gap-2">
                    <CheckCircle className="w-8 h-8 text-[#D1C7D6]" />
                    <p className="text-xs">Your calendar is completely open!</p>
                  </div>
                ) : (
                  calendarEvents.map((item) => (
                    <div 
                      key={item.id}
                      className="p-3 rounded-xl bg-white border border-[#D1C7D6] flex items-center justify-between gap-3 text-xs shadow-sm"
                    >
                      <div className="space-y-0.5">
                        <p className="font-semibold text-[#4A154B] line-clamp-1">{item.title}</p>
                        <p className="text-[10px] text-[#00a892] font-mono font-semibold">{item.date} | {item.start_time} - {item.end_time}</p>
                      </div>
                      <button 
                        onClick={() => handleDeleteCalendarEvent(item.id)}
                        className="p-1.5 rounded-lg hover:bg-rose-50 hover:text-rose-600 text-[#4A154B]/70 transition cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))
                )}
              </div>
              
              <div className="mt-4 pt-3 border-t border-[#D1C7D6]/60 flex justify-end">
                <button 
                  onClick={() => setShowCalendarModal(false)}
                  className="px-4 py-2 bg-[#D1C7D6]/25 hover:bg-[#D1C7D6]/45 text-[#4A154B] text-xs font-semibold rounded-lg cursor-pointer"
                >
                  Close & Apply
                </button>
              </div>
            </div>

          </div>
        </div>
      )}

      {/* EVENT DETAILS MODAL */}
      {selectedEvent && (
        <div className="fixed inset-0 bg-[#4A154B]/20 backdrop-blur-md flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-3xl w-full max-w-lg border border-[#D1C7D6] overflow-hidden shadow-2xl flex flex-col max-h-[90vh]">
            {/* Header image / banner */}
            <div className="h-48 relative bg-slate-50 shrink-0">
              <img 
                src={selectedEvent.image_url} 
                alt={selectedEvent.title} 
                className="w-full h-full object-cover"
                onError={(e) => {
                  e.target.src = "https://images.unsplash.com/photo-1540575467063-178a50c2df87?w=600&auto=format&fit=crop&q=60";
                }}
              />
              <div className="absolute inset-0 bg-gradient-to-t from-white via-transparent to-transparent"></div>
              
              {/* Category tag */}
              <div className="absolute top-4 left-4">
                <span className={`px-2.5 py-1 rounded-lg text-xs font-bold uppercase tracking-wider border glass-light ${getCategoryColor(selectedEvent.category)}`}>
                  {selectedEvent.category}
                </span>
              </div>
              
              {/* Close Button */}
              <button 
                onClick={() => setSelectedEvent(null)}
                className="absolute top-4 right-4 p-2 rounded-full bg-white/80 hover:bg-white text-[#4A154B] shadow-md transition cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Scrollable Content */}
            <div className="p-6 overflow-y-auto flex-1 space-y-4">
              <div>
                <h2 className="text-xl font-bold text-[#4A154B] leading-snug">{selectedEvent.title}</h2>
                <p className="text-xs text-[#00a892] font-semibold mt-1 uppercase tracking-wider">{selectedEvent.category} Event</p>
              </div>

              {/* Conflict Status Banner */}
              {selectedEvent.conflicting_event ? (
                <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs leading-relaxed flex items-start gap-2.5 shadow-sm">
                  <AlertCircle className="w-4.5 h-4.5 text-red-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold">Calendar Conflict:</span> Overlaps with your busy slot <span className="font-bold">"{selectedEvent.conflicting_event.title}"</span> on {selectedEvent.date} ({selectedEvent.conflicting_event.start_time} - {selectedEvent.conflicting_event.end_time}).
                  </div>
                </div>
              ) : (
                <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs leading-relaxed flex items-start gap-2.5 shadow-sm">
                  <CheckCircle className="w-4.5 h-4.5 text-emerald-500 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold">Calendar Check:</span> You are free! No conflicts found in your schedule.
                  </div>
                </div>
              )}

              {/* Event details block */}
              <div className="p-4 rounded-2xl bg-slate-50 border border-[#D1C7D6]/50 space-y-2.5 text-xs text-[#4A154B]/80">
                <div className="flex items-center gap-2">
                  <MapPin className="w-4 h-4 text-[#00BFA5] shrink-0" />
                  <span className="font-medium">{selectedEvent.location}</span>
                </div>
                <div className="flex items-center gap-2">
                  <Calendar className="w-4 h-4 text-[#00BFA5] shrink-0" />
                  <span className="font-medium">{selectedEvent.date}</span>
                  <span className="text-[#D1C7D6]">|</span>
                  <Clock className="w-4 h-4 text-[#00BFA5] shrink-0" />
                  <span className="font-medium">{selectedEvent.time}</span>
                </div>
                <div className="flex items-center gap-2">
                  <DollarSign className="w-4 h-4 text-[#00BFA5] shrink-0" />
                  {selectedEvent.price.toLowerCase().includes("register") ? (
                    <a 
                      href={getRegisterUrl(selectedEvent)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-bold px-2.5 py-1 rounded bg-[#00BFA5]/10 hover:bg-[#00BFA5]/20 border border-[#00BFA5]/40 text-[#00a892] text-[11px] flex items-center gap-1.5 transition"
                      title="Click to register"
                    >
                      {selectedEvent.price} ↗
                    </a>
                  ) : (
                    <span className="font-semibold px-2 py-0.5 rounded bg-[#D1C7D6]/20 border border-[#D1C7D6] text-[#4A154B]">
                      {selectedEvent.price}
                    </span>
                  )}
                </div>
              </div>

              {/* Description */}
              <div className="space-y-1.5">
                <h4 className="text-xs font-bold text-[#4A154B]/60 uppercase tracking-wider">About the event</h4>
                <p className="text-xs text-[#4A154B]/80 leading-relaxed">{selectedEvent.description}</p>
              </div>

              {/* Why you'll love it */}
              {selectedEvent.why_you_love_it && (
                <div className="p-3.5 rounded-xl bg-[#4A154B]/5 border border-[#D1C7D6]/60 text-[#4A154B] text-xs italic leading-relaxed">
                  <div className="flex items-start gap-2">
                    <Sparkles className="w-4.5 h-4.5 text-[#00BFA5] shrink-0 mt-0.5" />
                    <p>"{selectedEvent.why_you_love_it}"</p>
                  </div>
                </div>
              )}
            </div>

            {/* Footer buttons */}
            <div className="p-4 border-t border-[#D1C7D6]/50 bg-slate-50 shrink-0 flex items-center justify-between gap-3">
              <button 
                onClick={() => setSelectedEvent(null)}
                className="px-5 py-2.5 rounded-xl border border-[#D1C7D6] hover:bg-slate-100 text-xs font-bold text-[#4A154B] cursor-pointer"
              >
                Close
              </button>
              
              <a 
                href={getRegisterUrl(selectedEvent)} 
                target="_blank" 
                rel="noopener noreferrer"
                className="btn-grad text-white px-6 py-2.5 rounded-xl font-bold flex items-center justify-center gap-1.5 text-xs shadow-md shadow-[#00BFA5]/20 hover:brightness-105"
              >
                Register Now
              </a>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

import os
import re

import json
import shutil
from typing import List
from jinja2 import Environment, FileSystemLoader, select_autoescape
from .models import Ticket, CannedResponse
from xhtml2pdf import pisa
from io import BytesIO



CSS_CONTENT = """
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; padding: 20px; background: #f4f4f9; color: #333; }
.container { max-width: 1200px; margin: 0 auto; background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
h1, h2 { margin-bottom: 20px; color: #2c3e50; }
a { color: #0066cc; text-decoration: none; }
a:hover { text-decoration: underline; }
.menu { margin-bottom: 20px; display: flex; gap: 10px; }
.menu a { padding: 10px 20px; background: #e9ecef; border-radius: 4px; color: #495057; font-weight: bold; }
.menu a.active { background: #0066cc; color: white; }
table { width: 100%; border-collapse: collapse; margin-bottom: 20px; }
th, td { padding: 12px; text-align: left; border-bottom: 1px solid #eee; }
th { background: #f8f9fa; cursor: pointer; font-weight: 600; color: #495057; }
tr:hover { background: #f1f1f1; }
input[type="text"] { width: 100%; padding: 12px; margin-bottom: 20px; border: 1px solid #ced4da; border-radius: 4px; box-sizing: border-box; }

/* Ticket Detail */
.header { background: #f8f9fa; padding: 20px; border-radius: 8px; margin-bottom: 20px; border: 1px solid #e9ecef; }
.h-row { display: flex; justify-content: space-between; margin-bottom: 10px; }
.thread-entry { border: 1px solid #dee2e6; margin-bottom: 20px; border-radius: 4px; overflow: hidden; background: white; }
.thread-header { background: #e9ecef; padding: 12px; border-bottom: 1px solid #dee2e6; display: flex; justify-content: space-between; font-weight: bold; color: #495057; }
.thread-body { padding: 20px; white-space: pre-wrap; line-height: 1.6; }
.attachments { padding: 15px; background: #f8f9fa; border-top: 1px solid #dee2e6; font-size: 0.9em; }
.meta-table th { width: 200px; color: #6c757d; }
.raw-content { padding: 20px; border: 1px solid #ddd; border-radius: 4px; background: #fff; }

/* Pagination */
.pagination { margin-top: 20px; display: flex; justify-content: center; gap: 5px; }
.pagination button { padding: 5px 10px; cursor: pointer; border: 1px solid #ccc; background: #fff; }
.pagination button.active { background: #007bff; color: white; border-color: #007bff; }
.hidden-row { display: none; }
#totalCount { font-weight: bold; }
"""

MASTER_INDEX_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Archive Dashboard</title>
    <link rel="stylesheet" href="assets/style.css">
</head>
<body>
    <div class="container" style="text-align: center; padding: 50px;">
        <h1>TIC Archive Dashboard</h1>
        <p>Select a section to browse:</p>
        <div class="menu" style="justify-content: center;">
            <a href="open_tickets.html">Open Tickets</a>
            <a href="closed_tickets.html">Closed Tickets</a>
            <a href="canned_responses.html">Canned Responses</a>
        </div>
        <p style="margin-top: 50px; color: #888;">Generated Archive</p>
    </div>
</body>
</html>
"""

TICKET_LIST_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{{ title }} - TIC Archive</title>
    <link rel="stylesheet" href="assets/style.css">
    <style>
        body, html { height: 100%; margin: 0; padding: 0; overflow: hidden; background: #f4f4f9; }
        .container { 
            display: flex; 
            flex-direction: column; 
            height: 100vh; 
            max-width: 100% !important; 
            margin: 0; 
            padding: 0; 
            background: transparent; 
            box-shadow: none; 
            border-radius: 0;
        }
        
        /* Header Area */
        .top-bar {
            background: white;
            padding: 10px 20px;
            border-bottom: 1px solid #ddd;
            display: flex;
            align-items: center;
            flex-shrink: 0;
            justify-content: space-between;
        }
        .top-bar h1 { margin: 0; font-size: 1.2rem; margin-right: 20px; }
        .menu { margin: 0; display: inline-flex; }
        .menu a { padding: 5px 15px; font-size: 0.9em; }
        
        /* Split Layout */
        .split-view {
            display: flex;
            flex: 1;
            overflow: hidden;
        }
        
        /* Sidebar (List) */
        .sidebar {
            width: 400px;
            background: white;
            border-right: 1px solid #ddd;
            display: flex;
            flex-direction: column;
            flex-shrink: 0;
        }
        
        .list-controls {
            padding: 10px;
            background: #f8f9fa;
            border-bottom: 1px solid #eee;
            flex-shrink: 0;
        }
        
        #searchBox { 
            width: 100%; 
            padding: 8px; 
            margin-bottom: 5px; 
            border: 1px solid #ced4da; 
            border-radius: 4px; 
            box-sizing: border-box; 
        }
        
        .list-stats { font-size: 0.8em; color: #666; margin-bottom: 5px; }

        .ticket-list-container {
            flex: 1;
            overflow-y: auto;
        }
        
        .ticket-item {
            padding: 10px 15px;
            border-bottom: 1px solid #eee;
            cursor: pointer;
            transition: background 0.1s;
        }
        .ticket-item:hover { background: #f1f8ff; }
        .ticket-item.active { background: #e3f2fd; border-left: 4px solid #007bff; }
        
        .t-subject { font-weight: 600; color: #333; display: block; margin-bottom: 2px; }
        .t-meta { font-size: 0.85em; color: #666; display: flex; justify-content: space-between; }
        .t-sender { color: #555; }
        
        /* Content Area (Iframe) */
        .content-pane {
            flex: 1;
            background: white;
            display: flex;
            flex-direction: column;
        }
        
        iframe {
            flex: 1;
            width: 100%;
            height: 100%;
            border: none;
        }
        
        .placeholder {
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100%;
            color: #999;
            font-size: 1.2em;
        }
        
        /* Pagination controls in sidebar footer? */
        .pagination-footer {
            padding: 10px;
            border-top: 1px solid #eee;
            text-align: center;
            flex-shrink: 0;
            background: white;
        }
        .pagination button { padding: 4px 8px; font-size: 0.85em; }
        
        .hidden { display: none; }
        
    </style>
</head>
<body>
    <div class="container">
        <!-- Top Navigation -->
        <div class="top-bar">
            <div style="display:flex; align-items:center">
                <h1>{{ title }}</h1>
                <div class="menu">
                    <a href="index.html">Dashboard</a>
                    <a href="open_tickets.html" class="{% if type == 'open' %}active{% endif %}">Open</a>
                    <a href="closed_tickets.html" class="{% if type == 'closed' %}active{% endif %}">Closed</a>
                    <a href="canned_responses.html">Canned</a>
                </div>
            </div>
            <div>
                 <!-- Maybe extra tools here -->
            </div>
        </div>

        <!-- Split View -->
        <div class="split-view">
            <!-- Left Sidebar -->
            <div class="sidebar">
            <div class="list-controls">
                    <input type="text" id="searchBox" placeholder="Search subject, sender, number..." onkeyup="filterList()">
                    
                    <!-- Sort Controls -->
                    <div style="margin-bottom: 5px; display: flex; gap: 5px;">
                        <button onclick="sortList('date', 'desc')" style="flex:1; cursor:pointer;">Newest</button>
                        <button onclick="sortList('date', 'asc')" style="flex:1; cursor:pointer;">Oldest</button>
                    </div>
                    
                    <div class="list-stats">
                        Showing <span id="showingCount">0</span> of <span id="totalCount">{{ tickets|length }}</span>
                    </div>
                </div>
                
                <div class="ticket-list-container" id="ticketList">
                    {% for t in tickets %}
                    <div class="ticket-item" onclick="loadTicket(this, 'tickets/{{ t.ticket_number }}/index.html')" 
                         data-search="{{ t.ticket_number }} {{ t.subject }} {{ t.sender }}"
                         data-date="{{ t.timestamp }}"
                         data-subject="{{ t.subject }}">
                        <span class="t-subject"><span style="color:#888; font-weight:normal; margin-right:5px;">{{ loop.index }}.</span> #{{ t.ticket_number }} {{ t.subject }}</span>
                        <div class="t-meta">
                            <span class="t-sender">{{ t.sender }}</span>
                            <span>{{ t.timestamp.split(' ')[0] }}</span>
                        </div>
                    </div>
                    {% endfor %}
                </div>
                
                <div class="pagination-footer" id="paginationControls">
                    <!-- Pagination JS will populate -->
                </div>
            </div>

            <!-- Right Content -->
            <div class="content-pane">
                <iframe name="previewFrame" id="previewFrame" src=""></iframe>
                <div id="placeholder" class="placeholder">Select a ticket to view details</div>
            </div>
        </div>
    </div>

    <script>
        const ROWS_PER_PAGE = 50;
        let currentPage = 1;
        // Collect all ticket items
        let allItems = Array.from(document.querySelectorAll('.ticket-item'));
        let filteredItems = [...allItems]; // Start with all

        function loadTicket(el, url) {
            // Highlight
            document.querySelectorAll('.ticket-item').forEach(i => i.classList.remove('active'));
            el.classList.add('active');
            
            // Load iframe
            document.getElementById('previewFrame').src = url;
            document.getElementById('placeholder').style.display = 'none';
        }
        
        // Sorting Logic
        function parseDate(str) {
            // "2/4/25 3:39 PM" -> using JS Date
            // We might need to handle the narrow no-break space if present
            // sanitize:
            const s = str.replace(/\u202f/g, ' '); 
            return new Date(s).getTime() || 0;
        }

        function sortList(key, order) {
            filteredItems.sort((a, b) => {
                let valA, valB;
                if (key === 'date') {
                    valA = parseDate(a.getAttribute('data-date'));
                    valB = parseDate(b.getAttribute('data-date'));
                } else if (key === 'subject') {
                    valA = a.getAttribute('data-subject').toLowerCase();
                    valB = b.getAttribute('data-subject').toLowerCase();
                }
                
                if (valA < valB) return order === 'asc' ? -1 : 1;
                if (valA > valB) return order === 'asc' ? 1 : -1;
                return 0;
            });
            
            currentPage = 1; // Reset to first page
            renderList();
        }

        function renderList() {
             // Clear container
            const container = document.getElementById('ticketList');
            container.innerHTML = '';
            
            const start = (currentPage - 1) * ROWS_PER_PAGE;
            const end = start + ROWS_PER_PAGE;
            
            // Get slice of FILTERED and SORTED items
            const slice = filteredItems.slice(start, end);
            
            // We physically re-append them to show them in order
            // Note: This is different from previous valid-only show/hide
            // Re-appending is needed for visual sort order.
            
            slice.forEach(item => {
                item.style.display = '';
                item.classList.remove('hidden');
                container.appendChild(item);
            });
            
            document.getElementById('showingCount').innerText = slice.length;
            document.getElementById('totalCount').innerText = filteredItems.length;
            
            renderPagination();
            container.scrollTop = 0;
        }

        function renderPagination() {
            const totalPages = Math.ceil(filteredItems.length / ROWS_PER_PAGE);
            const controls = document.getElementById('paginationControls');
            controls.innerHTML = '';
            
            if (totalPages <= 1) return;

            const makeBtn = (text, page, active=false) => {
                const btn = document.createElement('button');
                btn.innerText = text;
                if (active) {
                    btn.style.fontWeight = 'bold';
                    btn.style.backgroundColor = '#007bff';
                    btn.style.color = 'white';
                    btn.style.border = 'none';
                    btn.style.borderRadius = '3px';
                }
                btn.style.margin = '0 2px';
                btn.onclick = () => { currentPage = page; renderList(); };
                controls.appendChild(btn);
            };

            // Simple Pagination
            makeBtn('<<', 1);
            if(currentPage > 1) makeBtn('<', currentPage - 1);
            
            let startP = Math.max(1, currentPage - 2);
            let endP = Math.min(totalPages, currentPage + 2);
            
            for(let i=startP; i<=endP; i++) {
                makeBtn(i, i, i===currentPage);
            }
            
            if(currentPage < totalPages) makeBtn('>', currentPage + 1);
            makeBtn('>>', totalPages);
        }

        function filterList() {
            const query = document.getElementById('searchBox').value.toLowerCase();
            if (!query) {
                // If no query, we revert to allItems (but we want to keep current sort?)
                // Actually 'allItems' is just the DOM elements collection. 
                // We should probably just filter 'allItems' again.
                // But 'allItems' might not be sorted. 
                // Let's just reset filteredItems to allItems.
                filteredItems = [...allItems];
            } else {
                filteredItems = allItems.filter(item => {
                    return item.getAttribute('data-search').toLowerCase().includes(query);
                });
            }
            // Re-apply current sort? For now just render. 
            // Better: call sortList with current default? 
            // Or just keep the order they are in allItems (which is initially server sorted).
            currentPage = 1;
            renderList();
        }

        // Initialize
        renderList();
    </script>
</body>
</html>
"""


CANNED_LIST_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Canned Responses</title>
    <link rel="stylesheet" href="assets/style.css">
    <style>
        body, html { height: 100%; margin: 0; padding: 0; overflow: hidden; background: #f4f4f9; }
        .container { 
            display: flex; 
            flex-direction: column; 
            height: 100vh; 
            max-width: 100% !important; 
            margin: 0; 
            padding: 0; 
            background: transparent; 
            box-shadow: none; 
            border-radius: 0;
        }
        
        /* Header Area */
        .top-bar {
            background: white;
            padding: 10px 20px;
            border-bottom: 1px solid #ddd;
            display: flex;
            align-items: center;
            flex-shrink: 0;
            justify-content: space-between;
        }
        .top-bar h1 { margin: 0; font-size: 1.2rem; margin-right: 20px; }
        .menu { margin: 0; display: inline-flex; }
        .menu a { padding: 5px 15px; font-size: 0.9em; }
        
        /* Split Layout */
        .split-view {
            display: flex;
            flex: 1;
            overflow: hidden;
        }
        
        /* Sidebar (List) */
        .sidebar {
            width: 400px;
            background: white;
            border-right: 1px solid #ddd;
            display: flex;
            flex-direction: column;
            flex-shrink: 0;
        }
        
        .list-controls {
            padding: 10px;
            background: #f8f9fa;
            border-bottom: 1px solid #eee;
            flex-shrink: 0;
        }
        
        #searchBox { 
            width: 100%; 
            padding: 8px; 
            margin-bottom: 5px; 
            border: 1px solid #ced4da; 
            border-radius: 4px; 
            box-sizing: border-box; 
        }
        
        .list-stats { font-size: 0.8em; color: #666; margin-bottom: 5px; }

        .ticket-list-container {
            flex: 1;
            overflow-y: auto;
        }
        
        .ticket-item {
            padding: 10px 15px;
            border-bottom: 1px solid #eee;
            cursor: pointer;
            transition: background 0.1s;
        }
        .ticket-item:hover { background: #f1f8ff; }
        .ticket-item.active { background: #e3f2fd; border-left: 4px solid #007bff; }
        
        .t-subject { font-weight: 600; color: #333; display: block; margin-bottom: 2px; }
        .t-meta { font-size: 0.85em; color: #666; display: flex; justify-content: space-between; }
        .t-sender { color: #555; }
        
        /* Content Area (Iframe) */
        .content-pane {
            flex: 1;
            background: white;
            display: flex;
            flex-direction: column;
        }
        
        iframe {
            flex: 1;
            width: 100%;
            height: 100%;
            border: none;
        }
        
        .placeholder {
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100%;
            color: #999;
            font-size: 1.2em;
        }
        
        /* Pagination controls in sidebar footer? */
        .pagination-footer {
            padding: 10px;
            border-top: 1px solid #eee;
            text-align: center;
            flex-shrink: 0;
            background: white;
        }
        .pagination button { padding: 4px 8px; font-size: 0.85em; }
        
        .hidden { display: none; }
    </style>
</head>
<body>
    <div class="container">
        <!-- Top Navigation -->
        <div class="top-bar">
            <div style="display:flex; align-items:center">
                <h1>Canned Responses</h1>
                <div class="menu">
                    <a href="index.html">Dashboard</a>
                    <a href="open_tickets.html">Open</a>
                    <a href="closed_tickets.html">Closed</a>
                    <a href="canned_responses.html" class="active">Canned</a>
                </div>
            </div>
        </div>

        <!-- Split View -->
        <div class="split-view">
            <!-- Left Sidebar -->
            <div class="sidebar">
                <div class="list-controls">
                    <input type="text" id="searchBox" placeholder="Search responses..." onkeyup="filterList()">
                    <div class="list-stats">
                        Showing <span id="showingCount">0</span> of <span id="totalCount">{{ responses|length }}</span>
                    </div>
                </div>
                
                <div class="ticket-list-container" id="ticketList">
                    {% for c in responses %}
                    <div class="ticket-item" onclick="loadItem(this, 'canned/{{ c.id }}.html')" data-search="{{ c.title }}">
                        <span class="t-subject"><span style="color:#888; font-weight:normal; margin-right:5px;">{{ loop.index }}.</span> {{ c.title }}</span>
                        <div class="t-meta">
                            <span class="t-sender">{{ c.department }}</span>
                            <span>{{ c.status }}</span>
                        </div>
                    </div>
                    {% endfor %}
                </div>
                
                <div class="pagination-footer" id="paginationControls">
                    <!-- Pagination JS will populate -->
                </div>
            </div>

            <!-- Right Content -->
            <div class="content-pane">
                <iframe name="previewFrame" id="previewFrame" src=""></iframe>
                <div id="placeholder" class="placeholder">Select a response to view details</div>
            </div>
        </div>
    </div>
    
    <script>
        // Reusing same logic as tickets but adapted var names
        const ROWS_PER_PAGE = 50;
        let currentPage = 1;
        let allItems = Array.from(document.querySelectorAll('.ticket-item'));
        let filteredItems = allItems;

        function loadItem(el, url) {
            document.querySelectorAll('.ticket-item').forEach(i => i.classList.remove('active'));
            el.classList.add('active');
            document.getElementById('previewFrame').src = url;
            document.getElementById('placeholder').style.display = 'none';
        }

        function renderList() {
            const start = (currentPage - 1) * ROWS_PER_PAGE;
            const end = start + ROWS_PER_PAGE;
            const slice = filteredItems.slice(start, end);
            const sliceSet = new Set(slice);
            
            allItems.forEach(item => {
                if (sliceSet.has(item)) {
                    item.classList.remove('hidden');
                    item.style.display = '';
                } else {
                    item.classList.add('hidden');
                    item.style.display = 'none';
                }
            });
            
            document.getElementById('showingCount').innerText = slice.length;
            document.getElementById('totalCount').innerText = filteredItems.length;
            renderPagination();
            document.getElementById('ticketList').scrollTop = 0;
        }

        function renderPagination() {
            const totalPages = Math.ceil(filteredItems.length / ROWS_PER_PAGE);
            const controls = document.getElementById('paginationControls');
            controls.innerHTML = '';
            if (totalPages <= 1) return;

            const makeBtn = (text, page, active=false) => {
                const btn = document.createElement('button');
                btn.innerText = text;
                if (active) {
                    btn.style.fontWeight = 'bold';
                    btn.style.backgroundColor = '#007bff';
                    btn.style.color = 'white';
                    btn.style.border = 'none';
                    btn.style.borderRadius = '3px';
                }
                btn.style.margin = '0 2px';
                btn.onclick = () => { currentPage = page; renderList(); };
                controls.appendChild(btn);
            };

            makeBtn('<<', 1);
            if(currentPage > 1) makeBtn('<', currentPage - 1);
            makeBtn(`${currentPage} / ${totalPages}`, currentPage, true);
             if(currentPage < totalPages) makeBtn('>', currentPage + 1);
             makeBtn('>>', totalPages);
        }

        function filterList() {
            const query = document.getElementById('searchBox').value.toLowerCase();
            if (!query) { filteredItems = allItems; } else {
                filteredItems = allItems.filter(item => {
                    return item.getAttribute('data-search').toLowerCase().includes(query);
                });
            }
            currentPage = 1;
            renderList();
        }

        renderList();
    </script>
</body>
</html>
"""

CANNED_DETAIL_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{{ resp.title }}</title>
    <link rel="stylesheet" href="../assets/style.css">
</head>
<body>
    <div class="container">
        <div class="menu">
            <a href="../canned_responses.html">Back to List</a>
        </div>
        <h1>{{ resp.title }}</h1>
        <div class="header">
            <div class="h-row">
                <span><strong>Status:</strong> {{ resp.status }}</span>
                <span><strong>Department:</strong> {{ resp.department }}</span>
            </div>
            <div class="h-row">
                <span><strong>Updated:</strong> {{ resp.updated }}</span>
            </div>
        </div>
        <div class="raw-content">
            {{ resp.full_html_content | safe }}
        </div>
    </div>
</body>
</html>
"""

JS_CONTENT = """
function filterTable() {
    var input, filter, table, tr, td, i, txtValue;
    input = document.getElementById("searchInput");
    filter = input.value.toUpperCase();
    table = document.getElementById("dataTable");
    tr = table.getElementsByTagName("tr");
    for (i = 0; i < tr.length; i++) {
        if (tr[i].getElementsByTagName("th").length > 0) continue; 
        var rowText = tr[i].textContent || tr[i].innerText;
        if (rowText.toUpperCase().indexOf(filter) > -1) {
            tr[i].style.display = "";
        } else {
            tr[i].style.display = "none";
        }
    }
}

function sortTable(n) {
    var table, rows, switching, i, x, y, shouldSwitch, dir, switchcount = 0;
    table = document.getElementById("dataTable");
    switching = true;
    dir = "asc"; 
    while (switching) {
        switching = false;
        rows = table.rows;
        for (i = 1; i < (rows.length - 1); i++) {
            shouldSwitch = false;
            x = rows[i].getElementsByTagName("TD")[n];
            y = rows[i + 1].getElementsByTagName("TD")[n];
            if (dir == "asc") {
                if (x.innerHTML.toLowerCase() > y.innerHTML.toLowerCase()) {
                    shouldSwitch = true;
                    break;
                }
            } else if (dir == "desc") {
                if (x.innerHTML.toLowerCase() < y.innerHTML.toLowerCase()) {
                    shouldSwitch = true;
                    break;
                }
            }
        }
        if (shouldSwitch) {
            rows[i].parentNode.insertBefore(rows[i + 1], rows[i]);
            switching = true;
            switchcount ++;      
        } else {
            if (switchcount == 0 && dir == "asc") {
                dir = "desc";
                switching = true;
            }
        }
    }
}
"""


INDEX_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Ticket Archive</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; padding: 20px; background: #f4f4f9; }
        .container { max-width: 1200px; margin: 0 auto; background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
        h1 { margin-bottom: 20px; }
        input[type="text"] { width: 100%; padding: 10px; margin-bottom: 20px; border: 1px solid #ddd; border-radius: 4px; box-sizing: border-box; }
        table { width: 100%; border-collapse: collapse; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #eee; }
        th { background: #f8f9fa; cursor: pointer; }
        tr:hover { background: #f1f1f1; }
        a { color: #0066cc; text-decoration: none; }
        a:hover { text-decoration: underline; }
        .status { padding: 4px 8px; border-radius: 4px; font-size: 0.85em; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Ticket Archive</h1>
        <input type="text" id="searchInput" onkeyup="filterTable()" placeholder="Search tickets...">
        <table id="ticketsTable">
            <thead>
                <tr>
                    <th onclick="sortTable(0)">Ticket #</th>
                    <th onclick="sortTable(1)">Date</th>
                    <th onclick="sortTable(2)">Subject</th>
                    <th onclick="sortTable(3)">Sender</th>
                    <th onclick="sortTable(4)">Assigned To</th>
                    <th>Links</th>
                </tr>
            </thead>
            <tbody>
                {% for ticket in tickets %}
                <tr>
                    <td><a href="tickets/{{ ticket.ticket_number }}/index.html">{{ ticket.ticket_number }}</a></td>
                    <td>{{ ticket.timestamp }}</td>
                    <td>{{ ticket.subject }}</td>
                    <td>{{ ticket.sender }}</td>
                    <td>{{ ticket.assigned_to }}</td>
                    <td><a href="{{ ticket.ticket_url }}" target="_blank">Original</a></td>
                </tr>
                {% endfor %}
            </tbody>
        </table>
    </div>

    <script>
        function filterTable() {
            var input, filter, table, tr, td, i, txtValue;
            input = document.getElementById("searchInput");
            filter = input.value.toUpperCase();
            table = document.getElementById("ticketsTable");
            tr = table.getElementsByTagName("tr");
            for (i = 0; i < tr.length; i++) {
                // Check all text content in the row
                if (tr[i].getElementsByTagName("th").length > 0) continue; 
                
                var rowText = tr[i].textContent || tr[i].innerText;
                if (rowText.toUpperCase().indexOf(filter) > -1) {
                    tr[i].style.display = "";
                } else {
                    tr[i].style.display = "none";
                }
            }
        }
        
        function sortTable(n) {
            var table, rows, switching, i, x, y, shouldSwitch, dir, switchcount = 0;
            table = document.getElementById("ticketsTable");
            switching = true;
            dir = "asc"; 
            while (switching) {
                switching = false;
                rows = table.rows;
                for (i = 1; i < (rows.length - 1); i++) {
                    shouldSwitch = false;
                    x = rows[i].getElementsByTagName("TD")[n];
                    y = rows[i + 1].getElementsByTagName("TD")[n];
                    if (dir == "asc") {
                        if (x.innerHTML.toLowerCase() > y.innerHTML.toLowerCase()) {
                            shouldSwitch = true;
                            break;
                        }
                    } else if (dir == "desc") {
                        if (x.innerHTML.toLowerCase() < y.innerHTML.toLowerCase()) {
                            shouldSwitch = true;
                            break;
                        }
                    }
                }
                if (shouldSwitch) {
                    rows[i].parentNode.insertBefore(rows[i + 1], rows[i]);
                    switching = true;
                    switchcount ++;      
                } else {
                    if (switchcount == 0 && dir == "asc") {
                        dir = "desc";
                        switching = true;
                    }
                }
            }
        }
    </script>
</body>
</html>
"""

TICKET_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Ticket #{{ ticket.ticket_number }} - {{ ticket.subject }}</title>
    <link rel="stylesheet" href="../../assets/style.css">
    <style>
        .header { background: #f8f9fa; padding: 20px; border-radius: 8px; margin-bottom: 20px; border: 1px solid #e9ecef; }
        .h-row { display: flex; justify-content: space-between; margin-bottom: 10px; }
        /* Hide back link if in iframe */
        .in-iframe .back-link { display: none; }
        /* Optional: Hide entire header in iframe if user feels it's redundant? 
           User said "same information". 
           Sidebar has: Subject, Number, Sender, Date.
           Header has: Subject, Number, Status, Date, Sender.
           It IS redundant. Let's hide it or compact it. 
           Compacting is safer. 
        */
        .in-iframe .header { padding: 10px; margin-bottom: 10px; }
        .in-iframe h1 { font-size: 1.2em; margin: 0 0 5px 0; }
    </style>
    <script>
        if (window.self !== window.top) {
            document.documentElement.classList.add('in-iframe');
        }
    </script>
</head>
<body>

    <div class="header">
        <h1>#{{ ticket.ticket_number }} {{ ticket.subject }}</h1>
        <div class="h-row">
            <span><strong>Status:</strong> {{ ticket.assigned_to }} (Assigned)</span>
            <span><strong>Date:</strong> {{ ticket.timestamp }}</span>
        </div>
        <div class="h-row">
            <span><strong>From:</strong> {{ ticket.sender }}</span>
            <span class="back-link"><a href="../../index.html">Back to Archive</a></span>
        </div>
    </div>

    <!-- Extracted Meta Data Tables -->
    {% for table in ticket.tables %}
    <table class="meta-table">
        {% for k, v in table.items() %}
        <tr><th>{{ k }}</th><td>{{ v }}</td></tr>
        {% endfor %}
    </table>
    {% endfor %}

    <!-- Thread -->
    {% for message in ticket.messages %}
    <div class="thread-entry">
        <div class="thread-header">
            <span>{{ message.sender }}</span>
            <span>{{ message.time }}</span>
        </div>
        <div class="thread-body">{{ message.body | safe }}</div>
        {% if message.attachments %}
        <div class="attachments">
            <strong>Attachments:</strong>
            <ul>
                {% for att in message.attachments %}
                <li><a href="attachments/{{ att.filename }}" target="_blank">{{ att.filename }}</a></li>
                {% endfor %}
            </ul>
        </div>
        {% endif %}
    </div>
    {% endfor %}
    
    <!-- Render raw HTML content if available and separate from messages -->
    {% if ticket.full_html_content and not ticket.messages %}
        <div class="raw-content">
            {{ ticket.full_html_content | safe }}
        </div>
    {% endif %}

</body>
</html>
"""

class Archiver:
    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        self.tickets_dir = os.path.join(output_dir, "tickets")
        self.assets_dir = os.path.join(output_dir, "assets")

    def setup(self):
        os.makedirs(self.tickets_dir, exist_ok=True)
        os.makedirs(self.assets_dir, exist_ok=True)
        os.makedirs(os.path.join(self.output_dir, "canned"), exist_ok=True)
        
        # Write CSS and JS
        with open(os.path.join(self.assets_dir, "style.css"), "w") as f:
            f.write(CSS_CONTENT)
        with open(os.path.join(self.assets_dir, "script.js"), "w") as f:
            f.write(JS_CONTENT)

    def archive_ticket(self, ticket: Ticket, skip_pdf: bool = False):
        t_dir = os.path.join(self.tickets_dir, ticket.ticket_number)
        att_dir = os.path.join(t_dir, "attachments")
        os.makedirs(att_dir, exist_ok=True)

        
        # Save Metadata
        with open(os.path.join(t_dir, "metadata.json"), "w") as f:
            json.dump({
                "id": ticket.ticket_id,
                "number": ticket.ticket_number,
                "subject": ticket.subject,
                "tables": ticket.tables,
                "summary": ticket.summary,
                # Add fields for dashboard reconstruction
                "sender": ticket.sender,
                "status": ticket.assigned_to, # Status/Assigned
                "date": ticket.timestamp,
                "list_category": ticket.list_category # CRITICAL for correct separation
            }, f, indent=4)


        # Save Inline Assets
        if ticket.assets:
            assets_dir = os.path.join(t_dir, "assets")
            os.makedirs(assets_dir, exist_ok=True)
            for asset in ticket.assets:
                # If data is None, it means we found it locally and linked it, so skip write.
                if asset.get('data') is None:
                    continue

                try:
                    asset_path = os.path.join(assets_dir, asset['filename'])
                    # If it exists, skip? Or overwrite? Overwrite is safer for updates.
                    with open(asset_path, "wb") as f:
                        f.write(asset['data'])
                except Exception as e:
                    print(f"Failed to save asset {asset['filename']}: {e}")

        # Generate HTML

        env = Environment(autoescape=select_autoescape(['html', 'xml']))
        template = env.from_string(TICKET_TEMPLATE)
        html_content = template.render(ticket=ticket)
        
        with open(os.path.join(t_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write(html_content)

        # Generate Markdown (Requested by user)
        md_content = f"# Ticket #{ticket.ticket_number}: {ticket.subject}\n\n"
        md_content += f"**Status**: {ticket.assigned_to}\n"
        md_content += f"**Date**: {ticket.timestamp}\n"
        md_content += f"**Sender**: {ticket.sender}\n\n"
        
        for table in ticket.tables:
            for k, v in table.items():
                md_content += f"- **{k}**: {v}\n"
            md_content += "\n"
            
        md_content += "## Conversation\n\n"
        if ticket.messages:
            for msg in ticket.messages:
                md_content += f"### {msg.sender} ({msg.time})\n"
                md_content += f"{msg.body}\n\n"
                if msg.attachments:
                    md_content += "**Attachments**:\n"
                    for att in msg.attachments:
                        md_content += f"- [{att.filename}](attachments/{att.filename})\n"
                md_content += "---\n\n"
        elif ticket.full_html_content:
             # Just dump text if no messages parsed
             md_content += "## Content\n\n(See HTML for full fidelity)\n"
             # We could try to strip HTML tags for MD, but for now just a placeholder is safer than raw HTML in MD
        else:
             md_content += "_No content scraped._\n"
        
        with open(os.path.join(t_dir, f"{ticket.ticket_number}.md"), "w", encoding="utf-8") as f:
            f.write(md_content)

        if skip_pdf:
            return

        # Generate PDF
        pdf_path = os.path.join(t_dir, f"{ticket.ticket_number}.pdf")

        
        # Inject PDF-specific CSS to force wrapping and prevent negative width errors
        # Also remove external CSS links to avoid parsing errors
        
        # Robust regex removal of external stylesheets
        pdf_html = re.sub(r'<link[^>]+rel=["\']stylesheet["\'][^>]*>', '', html_content)
        
        pdf_css = f"""
        <style>
            @page {{
                size: letter;
                margin: 1cm;
                @frame footer_frame {{
                    -pdf-frame-content: footer_content;
                    bottom: 0.5cm;
                    margin-left: 1cm;
                    margin-right: 1cm;
                    height: 1cm;
                }}
            }}
            body {{ font-family: Helvetica, sans-serif; font-size: 10pt; }}
            /* Force tables to behave */
            table {{ table-layout: fixed; width: 100% !important; word-break: break-all; margin: 0; padding: 0; }}
            td, th {{ word-wrap: break-word; overflow-wrap: break-word; max-width: 100%; white-space: normal; padding: 1px; margin: 0; }}
            img {{ max-width: 100%; height: auto; }}
            pre {{ white-space: pre-wrap; word-wrap: break-word; font-size: 8pt; }}
            .header {{ background: #eee; padding: 5px; border: 1px solid #ccc; }}
            
            /* Embed base CSS content to ensure consistent styling */
            {CSS_CONTENT}
        </style>
        """
        
        if "</head>" in pdf_html:
            pdf_html = pdf_html.replace("</head>", f"{pdf_css}</head>")
        else:
            pdf_html = f"{pdf_css}{pdf_html}"
        
        try:
            self.generate_pdf(pdf_html, pdf_path, base_url=t_dir)
        except Exception as e:
            # Log failure but continue
            # Since this is running in a worker, print might not show up or might interleave, 
            # but raising it was crashing the flow.
            # We catch it here so the HTML ver is saved but PDF is skipped.
            print(f"Failed to generate PDF for {ticket.ticket_number}: {e}")


    def generate_pdf(self, html_content: str, output_path: str, base_url: str):
        
        def link_callback(uri, rel):
            # Resolve paths, but if they fail or look external, ignore them to prevent crash
            try:
                # Handle images or other assets
                if uri.startswith("http"):
                    return None # Don't try to fetch web resources during PDF gen
                
                path = os.path.join(base_url, uri)
                if os.path.isfile(path):
                    return path
            except Exception:
                pass
            return None

        with open(output_path, "wb") as pdf_file:
            pisa_status = pisa.CreatePDF(
                html_content, dest=pdf_file, link_callback=link_callback
            )
        if pisa_status.err:
            print(f"Error creating PDF for {output_path}")

    def archive_canned_response(self, resp: CannedResponse):
        c_dir = os.path.join(self.output_dir, "canned")
        img_dir = os.path.join(c_dir, "assets")
        os.makedirs(img_dir, exist_ok=True)
        
        # Save assets (inline images)
        if hasattr(resp, 'assets'):
            for asset in resp.assets:
                with open(os.path.join(img_dir, asset['filename']), "wb") as f:
                    f.write(asset['data'])

        env = Environment(autoescape=select_autoescape(['html', 'xml']))
        template = env.from_string(CANNED_DETAIL_TEMPLATE)
        html = template.render(resp=resp)
        
        with open(os.path.join(c_dir, f"{resp.id}.html"), "w", encoding="utf-8") as f:
            f.write(html)

    def generate_dashboard(self, open_tickets: List[Ticket], closed_tickets: List[Ticket], canned_responses: List[CannedResponse]):
        # MERGE STRATEGY:
        # 1. Scan self.tickets_dir for all existing metadata.json files.
        # 2. Load them to rebuild the full list of tickets.
        # 3. Merge with the provided open/closed lists (preferring the new ones if duplicates).
        
        all_tickets = {} # ID -> Ticket
        
        # 1. Scan existing
        if os.path.exists(self.tickets_dir):
            for t_num in os.listdir(self.tickets_dir):
                meta_path = os.path.join(self.tickets_dir, t_num, "metadata.json")
                if os.path.isfile(meta_path):
                    try:
                        with open(meta_path, "r") as f:
                            data = json.load(f)
                            # Reconstruct minimal Ticket object for listing
                            t = Ticket(
                                ticket_id=data.get("id"),
                                ticket_number=data.get("number"),
                                subject=data.get("subject"),
                                sender=data.get("sender", "Unknown"), 
                                assigned_to=data.get("status", "Unknown"), 
                                timestamp=data.get("date", ""),
                                ticket_url="", 
                                summary="",
                                list_category=data.get("list_category", "open") # Default to open if missing (legacy)
                            )
                            # Recover status strict
                            
                            all_tickets[t.ticket_number] = t
                    except Exception:
                        pass
        
        # 2. Merge new tickets
        # We need to ensure new tickets have their status correct so we can split them.
        # The input lists `open_tickets` and `closed_tickets` come from the current run.
        
        for t in open_tickets:
            # t.current_status was a hack. usage list_category
            t.list_category = 'open' # Ensure
            all_tickets[t.ticket_number] = t
            
        for t in closed_tickets:
            t.list_category = 'closed'
            all_tickets[t.ticket_number] = t
            
        # 3. Split back into Open/Closed
        # Strict separation based on list_category
        
        final_open = []
        final_closed = []
        
        for t in all_tickets.values():
            if t.list_category == 'closed':
                final_closed.append(t)
            else:
                final_open.append(t)
        
        # Date Sorting Logic
        from datetime import datetime
        def parse_ts(t):
            try:
                from dateutil import parser
                return parser.parse(t.timestamp)
            except:
                return datetime.min

        final_open.sort(key=parse_ts, reverse=True)
        final_closed.sort(key=parse_ts, reverse=True)




        env = Environment(autoescape=select_autoescape(['html', 'xml']))
        
        # Master Index
        with open(os.path.join(self.output_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write(env.from_string(MASTER_INDEX_TEMPLATE).render())

        # Open Tickets List
        with open(os.path.join(self.output_dir, "open_tickets.html"), "w", encoding="utf-8") as f:
            f.write(env.from_string(TICKET_LIST_TEMPLATE).render(tickets=final_open, title="Open Tickets", type="open"))

        # Closed Tickets List
        with open(os.path.join(self.output_dir, "closed_tickets.html"), "w", encoding="utf-8") as f:
            f.write(env.from_string(TICKET_LIST_TEMPLATE).render(tickets=final_closed, title="Closed Tickets", type="closed"))

        # Canned Responses List (We should arguably merge these too, but they are fewer)
        with open(os.path.join(self.output_dir, "canned_responses.html"), "w", encoding="utf-8") as f:
            f.write(env.from_string(CANNED_LIST_TEMPLATE).render(responses=canned_responses))


    # Deprecated compatibility wrapper
    def generate_index(self, tickets: List[Ticket]):
        # Just assume they are 'open' or treat as generic for now
        self.generate_dashboard(tickets, [], [])


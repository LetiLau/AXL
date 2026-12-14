package com.axl.kiosk

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat

class MainActivity : AppCompatActivity() {

    companion object {
        private const val TAG = "AXL-MainActivity"
    }

    private lateinit var webView: WebView
    private lateinit var layoutOffline: LinearLayout
    private lateinit var tvStatus: TextView
    private lateinit var tvTargetUrl: TextView
    private lateinit var btnRetry: Button
    private lateinit var btnChangeIp: Button
    private lateinit var btnFloatingSetup: Button

    private var hasPageError = false
    private var isPageLoaded = false
    private var loadGeneration = 0
    private var hasAskedNotificationThisLaunch = false
    private val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var connectionWatchdog: Runnable? = null

    private val closeAppReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action == AudioStreamService.ACTION_CLOSE_APP) {
                Log.i(TAG, "Received CLOSE_APP broadcast from notification, closing MainActivity.")
                finishAndRemoveTask()
            }
        }
    }

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { permissions ->
        val recordAudioGranted = permissions[Manifest.permission.RECORD_AUDIO]
            ?: (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
        if (recordAudioGranted) {
            Log.i(TAG, "RECORD_AUDIO permission granted by user.")
            startAudioService()
        } else {
            Toast.makeText(
                this,
                "Permesso microfono indispensabile per ascoltare i comandi vocali!",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // 1. Keep screen on 24/7 for Kiosk mode
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        // 2. Hide system bars (immersive sticky mode)
        setupImmersiveFullscreen()

        setContentView(R.layout.activity_main)

        ContextCompat.registerReceiver(
            this,
            closeAppReceiver,
            IntentFilter(AudioStreamService.ACTION_CLOSE_APP),
            ContextCompat.RECEIVER_NOT_EXPORTED
        )

        webView = findViewById(R.id.webView)
        layoutOffline = findViewById(R.id.layoutOffline)
        tvStatus = findViewById(R.id.tvStatus)
        tvTargetUrl = findViewById(R.id.tvTargetUrl)
        btnRetry = findViewById(R.id.btnRetry)
        btnChangeIp = findViewById(R.id.btnChangeIp)
        btnFloatingSetup = findViewById(R.id.btnFloatingSetup)

        setupWebView()
        setupListeners()

        // 3. Check and request permissions
        checkAndRequestPermissions()

        // 4. Initial load or first-time setup prompt
        if (!KioskConfig.isConfigured(this)) {
            showOfflineScreen()
            showIpConfigDialog()
        } else {
            loadVisorUi()
        }
    }

    override fun onResume() {
        super.onResume()
        setupImmersiveFullscreen()
        // Ensure service is running if permissions are already granted
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            startAudioService()
        }
    }

    private fun setupImmersiveFullscreen() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val insetsController = WindowInsetsControllerCompat(window, window.decorView)
        insetsController.hide(WindowInsetsCompat.Type.systemBars())
        insetsController.systemBarsBehavior =
            WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) {
            setupImmersiveFullscreen()
        }
    }

    private fun setupWebView() {
        // Enable Chrome remote inspection over USB (chrome://inspect)
        WebView.setWebContentsDebuggingEnabled(true)

        webView.setBackgroundColor(Color.BLACK)
        val settings = webView.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.mediaPlaybackRequiresUserGesture = false
        // Bypass webview cache during development so edits to CSS/JS reflect immediately on reload
        settings.cacheMode = WebSettings.LOAD_NO_CACHE
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = true
        // Tag User-Agent so the Web UI detects it's running inside the official Android Kiosk app
        val defaultUa = settings.userAgentString ?: ""
        if (!defaultUa.contains("AXL-Kiosk")) {
            settings.userAgentString = "$defaultUa AXL-Kiosk/1.0"
        }

        // Bridge Web UI settings clicks directly to native Android Kiosk dialogs
        webView.addJavascriptInterface(object {
            @JavascriptInterface
            fun showIpConfig() {
                runOnUiThread { showIpConfigDialog() }
            }

            @JavascriptInterface
            fun reload() {
                runOnUiThread { reloadKioskWebUi() }
            }

            @JavascriptInterface
            fun exitKiosk() {
                runOnUiThread {
                    Toast.makeText(this@MainActivity, "Arresto A-X-L Kiosk e Microfono...", Toast.LENGTH_SHORT).show()
                    val stopIntent = Intent(this@MainActivity, AudioStreamService::class.java).apply {
                        action = AudioStreamService.ACTION_STOP
                    }
                    startService(stopIntent)
                    stopService(stopIntent)
                    webView.loadUrl("about:blank")
                    finishAffinity()
                }
            }

            @JavascriptInterface
            fun isKiosk(): Boolean = true

            @JavascriptInterface
            fun getKioskTelemetry(): String {
                return try {
                    KioskTelemetry.collect(this@MainActivity).toString()
                } catch (e: Exception) {
                    "{}"
                }
            }
        }, "AXLKiosk")

        webView.webViewClient = object : WebViewClient() {
            override fun onReceivedError(
                view: WebView?,
                request: WebResourceRequest?,
                error: WebResourceError?
            ) {
                super.onReceivedError(view, request, error)
                if (request?.isForMainFrame == true) {
                    hasPageError = true
                    val desc = error?.description?.toString() ?: "Connection refused or timeout"
                    val code = error?.errorCode ?: -1
                    Log.e(TAG, "WebView load failed [$code]: $desc")
                    showOfflineScreen("A-X-L MASTER UNREACHABLE\n[$desc ($code)]")
                }
            }

            @Deprecated("Deprecated in Java")
            override fun onReceivedError(
                view: WebView?,
                errorCode: Int,
                description: String?,
                failingUrl: String?
            ) {
                super.onReceivedError(view, errorCode, description, failingUrl)
                hasPageError = true
                Log.e(TAG, "WebView load failed legacy [$errorCode]: $description")
                showOfflineScreen("A-X-L MASTER UNREACHABLE\n[${description ?: "Error"} ($errorCode)]")
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                val safeUrl = url ?: ""
                if (safeUrl.isBlank() || safeUrl == "about:blank" || safeUrl.startsWith("chrome-error://") || !safeUrl.startsWith("http")) {
                    Log.w(TAG, "Ignoring non-content onPageFinished for URL: $safeUrl")
                    return
                }
                val expectedGen = loadGeneration
                view?.evaluateJavascript("Boolean(document.title && document.title.includes('A-X-L'))") { result ->
                    if (expectedGen == loadGeneration && !hasPageError && result == "true") {
                        connectionWatchdog?.let { mainHandler.removeCallbacks(it) }
                        isPageLoaded = true
                        layoutOffline.visibility = View.GONE
                        btnFloatingSetup.visibility = View.GONE
                    }
                }
            }
        }
    }

    private fun setupListeners() {
        btnRetry.setOnClickListener {
            loadVisorUi()
            reconnectAudioService()
        }

        btnChangeIp.setOnClickListener {
            showIpConfigDialog()
        }

        btnFloatingSetup.setOnClickListener {
            showIpConfigDialog()
        }

        // Long press anywhere on the root container opens the IP config dialog
        findViewById<View>(R.id.main_container).setOnLongClickListener {
            showIpConfigDialog()
            true
        }
    }

    private fun reloadKioskWebUi() {
        Toast.makeText(this, "Ricarica Visore in corso...", Toast.LENGTH_SHORT).show()
        webView.clearCache(true)
        loadVisorUi()
    }

    private fun loadVisorUi() {
        loadGeneration += 1
        val expectedGen = loadGeneration

        // Cancel any stuck/pending Chromium load before starting a fresh attempt
        connectionWatchdog?.let { mainHandler.removeCallbacks(it) }
        webView.stopLoading()

        hasPageError = false
        isPageLoaded = false
        val uiUrl = KioskConfig.getUiUrl(this)
        tvTargetUrl.text = uiUrl
        tvStatus.text = "CONNECTING TO MASTER..."
        layoutOffline.visibility = View.VISIBLE
        btnFloatingSetup.visibility = View.VISIBLE

        // Watchdog: if server does not respond within 4 seconds, abort stuck load and show offline screen
        val watchdog = Runnable {
            if (expectedGen == loadGeneration && !isPageLoaded && !isFinishing) {
                Log.w(TAG, "Web UI load timed out (gen=$expectedGen), stopping load and displaying offline setup overlay.")
                hasPageError = true
                webView.stopLoading()
                showOfflineScreen("A-X-L MASTER UNREACHABLE\n(Timeout: ${KioskConfig.getHost(this)}:${KioskConfig.getPort(this)})")
            }
        }
        connectionWatchdog = watchdog
        mainHandler.postDelayed(watchdog, 4000)

        webView.loadUrl(uiUrl)
    }

    private fun showOfflineScreen(statusMessage: String? = null) {
        connectionWatchdog?.let { mainHandler.removeCallbacks(it) }
        tvTargetUrl.text = KioskConfig.getUiUrl(this)
        tvStatus.text = statusMessage ?: "A-X-L MASTER UNREACHABLE"
        layoutOffline.visibility = View.VISIBLE
        btnFloatingSetup.visibility = View.VISIBLE
    }

    private fun showIpConfigDialog() {
        val currentHost = KioskConfig.getHost(this)
        val currentPort = KioskConfig.getPort(this)
        val currentName = KioskConfig.findSavedHostName(this, currentHost, currentPort) ?: ""

        val scrollView = ScrollView(this)
        val inputLayout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(44, 16, 44, 8)
        }
        scrollView.addView(inputLayout)

        val etName = EditText(this).apply {
            hint = "Profile name (es. Home, Hotspot)"
            setText(currentName)
            isSingleLine = true
        }
        val etHost = EditText(this).apply {
            hint = "IP Master (es. 192.168.1.100)"
            setText(currentHost)
            isSingleLine = true
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                1f
            ).apply {
                marginEnd = 12
            }
        }
        val etPort = EditText(this).apply {
            hint = "Port (default 8000)"
            setText(currentPort.toString())
            isSingleLine = true
            inputType = android.text.InputType.TYPE_CLASS_NUMBER
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                0.42f
            )
        }

        val hostPortRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
            addView(etHost)
            addView(etPort)
        }

        val savedRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                bottomMargin = 10
            }
        }

        val tvSavedDropdown = TextView(this).apply {
            textSize = 14f
            setTypeface(null, Typeface.BOLD)
            setPadding(20, 14, 20, 14)
            setBackgroundColor(Color.argb(30, 0, 210, 255))
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                1f
            )
        }

        val btnDeleteSelected = TextView(this).apply {
            text = "✕"
            textSize = 16f
            setTextColor(Color.parseColor("#FF5252"))
            setPadding(24, 12, 20, 12)
            setBackgroundColor(Color.argb(20, 255, 82, 82))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                marginStart = 8
            }
        }

        fun refreshSavedDropdownUi() {
            val savedHosts = KioskConfig.getSavedHosts(this)
            if (savedHosts.isEmpty()) {
                savedRow.visibility = View.GONE
                return
            }
            savedRow.visibility = View.VISIBLE
            val typedHost = etHost.text.toString().trim()
            val typedPort = etPort.text.toString().toIntOrNull() ?: 8000
            val matched = savedHosts.firstOrNull { it.host == typedHost && it.port == typedPort }
            tvSavedDropdown.text = if (matched != null) {
                "▾ Profile: ${matched.name} (${matched.host}:${matched.port})"
            } else {
                "▾ Host saved (${savedHosts.size}) — choose one"
            }
            btnDeleteSelected.visibility = if (matched != null) View.VISIBLE else View.GONE
        }

        tvSavedDropdown.setOnClickListener { anchor ->
            val savedHosts = KioskConfig.getSavedHosts(this)
            if (savedHosts.isEmpty()) return@setOnClickListener
            val typedHost = etHost.text.toString().trim()
            val typedPort = etPort.text.toString().toIntOrNull() ?: 8000

            val popup = PopupMenu(this, anchor)
            savedHosts.forEachIndexed { idx, saved ->
                val isSelected = saved.host == typedHost && saved.port == typedPort
                val prefix = if (isSelected) "✓ " else ""
                popup.menu.add(0, idx, idx, "$prefix${saved.name}  •  ${saved.host}:${saved.port}")
            }
            popup.setOnMenuItemClickListener { item ->
                val chosen = savedHosts.getOrNull(item.itemId) ?: return@setOnMenuItemClickListener false
                etName.setText(chosen.name)
                etHost.setText(chosen.host)
                etPort.setText(chosen.port.toString())
                refreshSavedDropdownUi()
                Toast.makeText(
                    this@MainActivity,
                    "Selected: ${chosen.name}",
                    Toast.LENGTH_SHORT
                ).show()
                true
            }
            popup.show()
        }

        btnDeleteSelected.setOnClickListener {
            val typedHost = etHost.text.toString().trim()
            val typedPort = etPort.text.toString().toIntOrNull() ?: 8000
            KioskConfig.deleteSavedHost(this, typedHost, typedPort)
            etName.setText("")
            refreshSavedDropdownUi()
            Toast.makeText(this, "Profile removed", Toast.LENGTH_SHORT).show()
        }

        savedRow.addView(tvSavedDropdown)
        savedRow.addView(btnDeleteSelected)
        refreshSavedDropdownUi()

        inputLayout.addView(savedRow)
        inputLayout.addView(etName)
        inputLayout.addView(hostPortRow)

        AlertDialog.Builder(this)
            .setTitle("Configure Master Server")
            .setView(scrollView)
            .setPositiveButton("Save and Connect") { _, _ ->
                val newName = etName.text.toString().trim()
                val newHost = etHost.text.toString().trim()
                val newPort = etPort.text.toString().toIntOrNull() ?: 8000
                if (newHost.isNotBlank()) {
                    KioskConfig.saveServerAddress(this, newHost, newPort)
                    if (newName.isNotBlank()) {
                        KioskConfig.saveHostProfile(this, newName, newHost, newPort)
                    }
                    Toast.makeText(this, "IP set: $newHost:$newPort", Toast.LENGTH_SHORT).show()
                    loadVisorUi()
                    reconnectAudioService()
                }
            }
            .setNegativeButton("Back", null)
            .show()
    }

    private fun checkAndRequestPermissions() {
        val permissionsToRequest = mutableListOf<String>()

        if (ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.RECORD_AUDIO
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            permissionsToRequest.add(Manifest.permission.RECORD_AUDIO)
        }

        val needsNotifications = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) != PackageManager.PERMISSION_GRANTED

        if (needsNotifications) {
            permissionsToRequest.add(Manifest.permission.POST_NOTIFICATIONS)
        }

        // Android 17+ Local Network Access Permission
        val localNetPerm = "android.permission.ACCESS_LOCAL_NETWORK"
        try {
            if (ContextCompat.checkSelfPermission(this, localNetPerm) != PackageManager.PERMISSION_GRANTED) {
                permissionsToRequest.add(localNetPerm)
            }
        } catch (_: Exception) {}

        if (permissionsToRequest.isNotEmpty()) {
            if (needsNotifications && !hasAskedNotificationThisLaunch && !isFinishing) {
                hasAskedNotificationThisLaunch = true
                showNotificationDisclaimerDialog(permissionsToRequest)
            } else {
                permissionLauncher.launch(permissionsToRequest.toTypedArray())
            }
        } else {
            startAudioService()
        }
    }

    private fun showNotificationDisclaimerDialog(permissionsToRequest: List<String>) {
        var isItalian = true

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(56, 40, 56, 16)
        }

        val headerRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                bottomMargin = 24
            }
        }

        val tvTitle = TextView(this).apply {
            textSize = 18f
            setTypeface(null, Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                1f
            )
        }

        val flagBg = android.graphics.drawable.GradientDrawable().apply {
            cornerRadius = 24f
            setColor(Color.argb(24, 128, 128, 128))
            setStroke(2, Color.argb(80, 128, 128, 128))
        }

        val langToggle = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = flagBg
            setPadding(18, 10, 18, 10)
            isClickable = true
            isFocusable = true
        }

        val ivFlag = ImageView(this).apply {
            layoutParams = LinearLayout.LayoutParams(48, 32).apply {
                marginEnd = 12
            }
            scaleType = ImageView.ScaleType.FIT_CENTER
        }

        val tvLang = TextView(this).apply {
            textSize = 12f
            setTypeface(null, Typeface.BOLD)
        }

        langToggle.addView(ivFlag)
        langToggle.addView(tvLang)

        headerRow.addView(tvTitle)
        headerRow.addView(langToggle)

        val tvMessage = TextView(this).apply {
            textSize = 15f
            setLineSpacing(4f, 1.15f)
        }

        container.addView(headerRow)
        container.addView(tvMessage)

        val dialog = AlertDialog.Builder(this)
            .setView(container)
            .setPositiveButton("Continua") { _, _ ->
                permissionLauncher.launch(permissionsToRequest.toTypedArray())
            }
            .setNegativeButton("Non ora") { _, _ ->
                val withoutNotif = permissionsToRequest.filter {
                    it != Manifest.permission.POST_NOTIFICATIONS
                }
                if (withoutNotif.isNotEmpty()) {
                    permissionLauncher.launch(withoutNotif.toTypedArray())
                } else if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                    startAudioService()
                }
            }
            .setCancelable(false)
            .create()

        fun applyLanguage() {
            if (isItalian) {
                tvTitle.text = "Permesso Notifiche A-X-L"
                tvMessage.text = "A-X-L utilizza una notifica di sistema solo per mantenere attivo il servizio vocale in background e offrirti i pulsanti rapidi (Apri / Chiudi).\n\nNessuna pubblicità, spam o notifiche promozionali."
                ivFlag.setImageResource(R.drawable.ic_flag_it)
                tvLang.text = "ITA"
                dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.text = "Continua"
                dialog.getButton(AlertDialog.BUTTON_NEGATIVE)?.text = "Non ora"
            } else {
                tvTitle.text = "A-X-L Notification Permission"
                tvMessage.text = "A-X-L uses a system notification solely to keep the background voice service running and give you quick controls (Open / Close).\n\nNo ads, spam, or promotional notifications."
                ivFlag.setImageResource(R.drawable.ic_flag_gb)
                tvLang.text = "ENG"
                dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.text = "Continue"
                dialog.getButton(AlertDialog.BUTTON_NEGATIVE)?.text = "Not now"
            }
        }

        langToggle.setOnClickListener {
            isItalian = !isItalian
            applyLanguage()
        }

        dialog.setOnShowListener {
            applyLanguage()
        }
        dialog.show()
    }

    private fun startAudioService() {
        val serviceIntent = Intent(this, AudioStreamService::class.java).apply {
            action = AudioStreamService.ACTION_START
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(serviceIntent)
        } else {
            startService(serviceIntent)
        }
    }

    private fun reconnectAudioService() {
        val reconnectIntent = Intent(this, AudioStreamService::class.java).apply {
            action = AudioStreamService.ACTION_RECONNECT
        }
        startService(reconnectIntent)
        // Also call start just in case it wasn't running
        startAudioService()
    }

    override fun onDestroy() {
        super.onDestroy()
        try {
            unregisterReceiver(closeAppReceiver)
        } catch (_: Exception) {}
        connectionWatchdog?.let { mainHandler.removeCallbacks(it) }
        webView.destroy()
    }
}

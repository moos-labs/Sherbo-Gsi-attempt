package com.moos.bloodspike.compose
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            var count by remember { mutableIntStateOf(0) }
            var name by remember { mutableStateOf("") }
            var greeting by remember { mutableStateOf("Hello, Guest!") }
            Column {
                Text("ComposeSpikeQ9Title", modifier = Modifier.testTag("lbl_title"))
                TextField(value = name, onValueChange = { name = it },
                    modifier = Modifier.testTag("name_input"))
                Button(onClick = { count += 1 },
                    modifier = Modifier.testTag("btn_increment")) { Text("Increment") }
                Button(onClick = {
                    greeting = "Hello, " + (if (name.trim().isEmpty()) "Guest" else name.trim()) + "!"
                }, modifier = Modifier.testTag("btn_greet")) { Text("Greet") }
                Text("Count: $count", modifier = Modifier.testTag("lbl_count"))
                Text(greeting, modifier = Modifier.testTag("lbl_greeting"))
            }
        }
    }
}

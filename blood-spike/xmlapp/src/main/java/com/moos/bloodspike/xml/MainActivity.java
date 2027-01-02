package com.moos.bloodspike.xml;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import androidx.appcompat.app.AppCompatActivity;
public class MainActivity extends AppCompatActivity {
    private int count = 0;
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        setContentView(R.layout.activity_main);
        final TextView lblCount = findViewById(R.id.lbl_count);
        final TextView lblGreeting = findViewById(R.id.lbl_greeting);
        final EditText nameInput = findViewById(R.id.name_input);
        ((Button) findViewById(R.id.btn_increment)).setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { count = count + 1; lblCount.setText("Count: " + count); }
        });
        ((Button) findViewById(R.id.btn_greet)).setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                String n = nameInput.getText().toString().trim();
                if (n.isEmpty()) n = "Guest";
                lblGreeting.setText("Hello, " + n + "!");
            }
        });
    }
}

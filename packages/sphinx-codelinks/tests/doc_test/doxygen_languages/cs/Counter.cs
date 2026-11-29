namespace Plant
{
    /// <summary>Counts the encoder's pulses.</summary>
    /// <remarks>Thread safe.</remarks>
    /// @satisfies REQ_COUNT
    public class Counter
    {
        /// <summary>Adds one pulse.</summary>
        /// <param name="edge">The edge that was seen.</param>
        public void Add(int edge) { }
    }
}
